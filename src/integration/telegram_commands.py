from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class DelayCommand:
    minutes: int


def parse_delay_command(message_text: str) -> Optional[DelayCommand]:
    if not message_text:
        return None
    text = message_text.strip()
    if not text.startswith("/delay"):
        return None

    parts = text.split()
    if len(parts) != 2:
        raise ValueError("Usage: /delay <minutes>")
    try:
        minutes = int(parts[1])
    except ValueError as exc:
        raise ValueError("Usage: /delay <minutes>") from exc
    return DelayCommand(minutes=minutes)


def is_whoami_command(message_text: str) -> bool:
    if not message_text:
        return False
    text = message_text.strip()
    return text in {"/whoami", "/whoami@cheap_messaging_service_bot"}
