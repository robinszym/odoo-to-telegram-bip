import json
import logging
import re
import time
import xmlrpc.client
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import requests

from src.config.integration_config import ConfigError, IntegrationConfig
from src.integration.smart_send import MentionEvent, SendAction, SmartSendEngine
from src.integration.telegram_commands import is_whoami_command, parse_delay_command


LOGGER = logging.getLogger("odoo_telegram_bridge")


@dataclass(frozen=True)
class MentionRecord:
    message_id: int
    dedupe_key: str
    target_user_id: str
    text: str
    source_url: str
    created_ts: float


class StateStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> Dict[str, Any]:
        if not self._path.exists():
            return {
                "last_message_id": 0,
                "delay_minutes": None,
                "telegram_update_offset": 0,
            }
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise RuntimeError(f"State file is not an object: {self._path}")
        return raw

    def save(self, state: Dict[str, Any]) -> None:
        temp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        temp_path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
        temp_path.replace(self._path)


class OdooClient:
    def __init__(self, cfg: IntegrationConfig) -> None:
        self._cfg = cfg
        common = xmlrpc.client.ServerProxy(f"{cfg.odoo_url}/xmlrpc/2/common")
        uid = common.authenticate(cfg.odoo_db, cfg.odoo_user, cfg.odoo_api_key, {})
        if not uid:
            raise RuntimeError("Odoo authentication failed")
        self._uid = uid
        self._models = xmlrpc.client.ServerProxy(f"{cfg.odoo_url}/xmlrpc/2/object")
        self._message_fields = self._discover_message_fields()
        self._partner_to_users = self._load_partner_to_users()
        LOGGER.info("Connected to Odoo as uid=%s", uid)

    def fetch_mentions_since(self, last_message_id: int, limit: int) -> List[MentionRecord]:
        domain = [["id", ">", last_message_id], ["message_type", "=", "comment"]]
        fields = self._message_fields
        rows: List[Dict[str, Any]] = self._execute(
            "mail.message",
            "search_read",
            [domain],
            {"fields": fields, "order": "id asc", "limit": limit},
        )

        mentions: List[MentionRecord] = []
        for row in rows:
            message_id = int(row["id"])
            users = self._extract_mentioned_users(row)
            if not users:
                continue

            model = row.get("model") or "mail.message"
            res_id = row.get("res_id") or message_id
            record_name = row.get("record_name") or ""
            source_url = (
                f"{self._cfg.odoo_url}/web#id={res_id}&model={model}&view_type=form"
            )
            body_text = _to_plain_text(row.get("body") or row.get("subject") or "")
            created_ts = time.time()

            for user_id in users:
                dedupe_key = f"{model}:{res_id}:{user_id}"
                message = (
                    f"{record_name or model} -> {body_text}"
                    if body_text
                    else f"{record_name or model} received a mention."
                )
                mentions.append(
                    MentionRecord(
                        message_id=message_id,
                        dedupe_key=dedupe_key,
                        target_user_id=str(user_id),
                        text=message,
                        source_url=source_url,
                        created_ts=created_ts,
                    )
                )
        return mentions

    def _discover_message_fields(self) -> List[str]:
        available: Dict[str, Any] = self._execute("mail.message", "fields_get", [], {"attributes": []})
        preferred = [
            "id",
            "model",
            "res_id",
            "record_name",
            "subject",
            "body",
            "message_type",
            "partner_ids",
            "notified_partner_ids",
            "needaction_partner_ids",
        ]
        return [name for name in preferred if name in available]

    def _load_partner_to_users(self) -> Dict[int, List[int]]:
        users: List[Dict[str, Any]] = self._execute(
            "res.users",
            "search_read",
            [[]],
            {"fields": ["id", "partner_id"], "limit": 5000},
        )
        partner_to_users: Dict[int, List[int]] = {}
        for user in users:
            partner_ref = user.get("partner_id")
            if not partner_ref:
                continue
            partner_id = int(partner_ref[0]) if isinstance(partner_ref, list) else int(partner_ref)
            partner_to_users.setdefault(partner_id, []).append(int(user["id"]))
        if not partner_to_users:
            raise RuntimeError("No Odoo users with partner links found; cannot resolve mentions")
        return partner_to_users

    def _extract_mentioned_users(self, message_row: Dict[str, Any]) -> Set[int]:
        partner_ids: Set[int] = set()
        for field in ("partner_ids", "notified_partner_ids", "needaction_partner_ids"):
            value = message_row.get(field)
            if not value:
                continue
            if isinstance(value, list):
                for partner in value:
                    if isinstance(partner, int):
                        partner_ids.add(partner)
        users: Set[int] = set()
        for partner_id in partner_ids:
            for user_id in self._partner_to_users.get(partner_id, []):
                users.add(user_id)
        return users

    def _execute(self, model: str, method: str, args: List[Any], kwargs: Dict[str, Any]) -> Any:
        return self._models.execute_kw(
            self._cfg.odoo_db,
            self._uid,
            self._cfg.odoo_api_key,
            model,
            method,
            args,
            kwargs,
        )


class TelegramClient:
    def __init__(self, token: str) -> None:
        self._token = token
        self._base_url = f"https://api.telegram.org/bot{token}"
        self._session = requests.Session()

    def send_message(self, chat_id: str, text: str, retries: int = 3) -> None:
        payload = {"chat_id": chat_id, "text": text}
        for attempt in range(1, retries + 1):
            response = self._session.post(f"{self._base_url}/sendMessage", json=payload, timeout=15)
            if response.ok and response.json().get("ok"):
                return
            if attempt == retries:
                raise RuntimeError(f"Telegram sendMessage failed: status={response.status_code} body={response.text}")
            backoff_seconds = 2 ** (attempt - 1)
            time.sleep(backoff_seconds)

    def get_updates(self, offset: int) -> Tuple[int, List[Dict[str, Any]]]:
        params = {"offset": offset, "timeout": 0}
        response = self._session.get(f"{self._base_url}/getUpdates", params=params, timeout=20)
        if not response.ok:
            raise RuntimeError(f"Telegram getUpdates failed: status={response.status_code}")
        body = response.json()
        if not body.get("ok"):
            raise RuntimeError(f"Telegram getUpdates returned error: {body}")
        updates: List[Dict[str, Any]] = body.get("result", [])
        next_offset = offset
        for item in updates:
            next_offset = max(next_offset, int(item["update_id"]) + 1)
        return next_offset, updates


class OdooTelegramBridge:
    def __init__(self, cfg: IntegrationConfig) -> None:
        self._cfg = cfg
        self._state_store = StateStore(cfg.state_file)
        self._state = self._state_store.load()
        self._user_map = cfg.load_user_map()
        self._odoo_client = OdooClient(cfg)
        self._telegram_client = TelegramClient(cfg.telegram_bot_token)
        initial_delay = self._state.get("delay_minutes") or cfg.default_delay_minutes
        self._smart_send = SmartSendEngine(
            default_delay_minutes=initial_delay,
            min_delay_minutes=cfg.min_delay_minutes,
            max_delay_minutes=cfg.max_delay_minutes,
        )

    def run_forever(self) -> None:
        LOGGER.info("Bridge started, poll_seconds=%s", self._cfg.poll_seconds)
        while True:
            try:
                self._run_iteration()
            except Exception:
                LOGGER.exception("Bridge iteration failed")
            time.sleep(self._cfg.poll_seconds)

    def _run_iteration(self) -> None:
        self._handle_telegram_commands()
        last_message_id = int(self._state.get("last_message_id", 0))
        mention_rows = self._odoo_client.fetch_mentions_since(last_message_id, self._cfg.batch_limit)

        max_seen_id = last_message_id
        for mention in mention_rows:
            max_seen_id = max(max_seen_id, mention.message_id)
            chat_id = self._user_map.get(mention.target_user_id)
            if chat_id is None:
                LOGGER.warning(
                    "Skipping mention with missing Telegram mapping for Odoo user id=%s message_id=%s",
                    mention.target_user_id,
                    mention.message_id,
                )
                continue

            event = MentionEvent(
                event_id=str(mention.message_id),
                dedupe_key=mention.dedupe_key,
                receiver_id=chat_id,
                text=mention.text,
                source_url=mention.source_url,
                created_ts=mention.created_ts,
            )
            action = self._smart_send.on_event(event)
            if action is not None:
                self._deliver(action)

        for action in self._smart_send.flush_due():
            self._deliver(action)

        self._state["last_message_id"] = max_seen_id
        self._state_store.save(self._state)

    def _deliver(self, action: SendAction) -> None:
        self._telegram_client.send_message(action.receiver_id, action.text)
        LOGGER.info(
            "notification_sent receiver=%s reason=%s events=%s key=%s",
            action.receiver_id,
            action.reason,
            ",".join(action.event_ids),
            action.dedupe_key,
        )

    def _handle_telegram_commands(self) -> None:
        offset = int(self._state.get("telegram_update_offset", 0))
        next_offset, updates = self._telegram_client.get_updates(offset)
        for update in updates:
            message = update.get("message") or {}
            text = message.get("text")
            if not text:
                continue
            chat_id = str((message.get("chat") or {}).get("id"))
            if chat_id == "None":
                continue
            if is_whoami_command(text):
                self._telegram_client.send_message(
                    chat_id,
                    f"Your chat_id is: {chat_id}",
                )
                continue

            parsed = parse_delay_command(text)
            if parsed is None:
                continue

            if chat_id not in set(self._user_map.values()):
                self._telegram_client.send_message(chat_id, "Unauthorized for /delay.")
                continue
            try:
                applied = self._smart_send.set_delay_minutes(parsed.minutes)
            except ValueError:
                self._telegram_client.send_message(
                    chat_id,
                    f"Delay must be between {self._cfg.min_delay_minutes} and {self._cfg.max_delay_minutes} minutes.",
                )
                continue
            self._state["delay_minutes"] = applied
            self._telegram_client.send_message(chat_id, f"Smart send delay updated to {applied} minute(s).")
            LOGGER.info("delay_updated chat_id=%s delay=%s", chat_id, applied)

        self._state["telegram_update_offset"] = next_offset


def _to_plain_text(html: str) -> str:
    stripped = re.sub(r"<[^>]+>", " ", html)
    normalized = re.sub(r"\s+", " ", stripped).strip()
    return normalized


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def main() -> None:
    cfg = IntegrationConfig.from_env()
    _configure_logging(cfg.log_level)
    bridge = OdooTelegramBridge(cfg)
    bridge.run_forever()


if __name__ == "__main__":
    try:
        main()
    except ConfigError as exc:
        raise SystemExit(f"Configuration error: {exc}") from exc
