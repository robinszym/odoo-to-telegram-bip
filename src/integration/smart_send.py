import hashlib
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class MentionEvent:
    event_id: str
    dedupe_key: str
    receiver_id: str
    text: str
    source_url: str
    created_ts: float


@dataclass
class SendAction:
    receiver_id: str
    text: str
    dedupe_key: str
    reason: str
    event_ids: List[str]
    source_url: str


@dataclass
class _PendingBucket:
    receiver_id: str
    first_seen_ts: float
    last_seen_ts: float
    source_url: str
    event_ids: List[str] = field(default_factory=list)
    snippets: List[str] = field(default_factory=list)

    def add(self, event: MentionEvent) -> None:
        self.last_seen_ts = max(self.last_seen_ts, event.created_ts)
        self.event_ids.append(event.event_id)
        self.snippets.append(event.text)


class SmartSendEngine:
    def __init__(
        self,
        *,
        default_delay_minutes: int,
        min_delay_minutes: int,
        max_delay_minutes: int,
        duplicate_window_seconds: int = 60,
    ) -> None:
        self._min_delay_minutes = min_delay_minutes
        self._max_delay_minutes = max_delay_minutes
        self._delay_minutes = default_delay_minutes
        self._delay_seconds = default_delay_minutes * 60
        self._duplicate_window_seconds = duplicate_window_seconds

        self._last_sent_ts_by_key: Dict[str, float] = {}
        self._pending_by_key: Dict[str, _PendingBucket] = {}
        self._recent_hashes: Dict[Tuple[str, str], float] = {}

    @property
    def delay_minutes(self) -> int:
        return self._delay_minutes

    def set_delay_minutes(self, minutes: int) -> int:
        if minutes < self._min_delay_minutes or minutes > self._max_delay_minutes:
            raise ValueError(
                f"Delay must be between {self._min_delay_minutes} and {self._max_delay_minutes} minutes"
            )
        self._delay_minutes = minutes
        self._delay_seconds = minutes * 60
        return self._delay_minutes

    def on_event(self, event: MentionEvent) -> Optional[SendAction]:
        now = event.created_ts
        if self._is_duplicate(event, now):
            return None

        last_sent = self._last_sent_ts_by_key.get(event.dedupe_key)
        if last_sent is None or now - last_sent >= self._delay_seconds:
            self._last_sent_ts_by_key[event.dedupe_key] = now
            return SendAction(
                receiver_id=event.receiver_id,
                text=self._format_single(event),
                dedupe_key=event.dedupe_key,
                reason="immediate",
                event_ids=[event.event_id],
                source_url=event.source_url,
            )

        bucket = self._pending_by_key.get(event.dedupe_key)
        if bucket is None:
            bucket = _PendingBucket(
                receiver_id=event.receiver_id,
                first_seen_ts=now,
                last_seen_ts=now,
                source_url=event.source_url,
            )
            self._pending_by_key[event.dedupe_key] = bucket
        bucket.add(event)
        return None

    def flush_due(self, now_ts: Optional[float] = None) -> List[SendAction]:
        now = now_ts or time.time()
        due_actions: List[SendAction] = []
        to_remove: List[str] = []
        for dedupe_key, bucket in self._pending_by_key.items():
            last_sent = self._last_sent_ts_by_key.get(dedupe_key, 0.0)
            if now - last_sent < self._delay_seconds:
                continue
            action = SendAction(
                receiver_id=bucket.receiver_id,
                text=self._format_digest(bucket),
                dedupe_key=dedupe_key,
                reason="debounced_digest",
                event_ids=list(bucket.event_ids),
                source_url=bucket.source_url,
            )
            due_actions.append(action)
            self._last_sent_ts_by_key[dedupe_key] = now
            to_remove.append(dedupe_key)
        for key in to_remove:
            self._pending_by_key.pop(key, None)
        self._gc_hashes(now)
        return due_actions

    def _is_duplicate(self, event: MentionEvent, now: float) -> bool:
        text_hash = hashlib.sha256(event.text.strip().encode("utf-8")).hexdigest()
        hash_key = (event.dedupe_key, text_hash)
        seen_at = self._recent_hashes.get(hash_key)
        if seen_at is not None and now - seen_at <= self._duplicate_window_seconds:
            return True
        self._recent_hashes[hash_key] = now
        return False

    def _gc_hashes(self, now: float) -> None:
        stale = [
            key
            for key, ts in self._recent_hashes.items()
            if now - ts > self._duplicate_window_seconds
        ]
        for key in stale:
            self._recent_hashes.pop(key, None)

    @staticmethod
    def _format_single(event: MentionEvent) -> str:
        return (
            "New Odoo mention\n"
            f"{event.text}\n"
            f"Source: {event.source_url}"
        )

    @staticmethod
    def _format_digest(bucket: _PendingBucket) -> str:
        count = len(bucket.event_ids)
        latest = bucket.snippets[-1] if bucket.snippets else ""
        return (
            f"You have {count} new Odoo mention updates.\n"
            f"Latest: {latest}\n"
            f"Source: {bucket.source_url}"
        )
