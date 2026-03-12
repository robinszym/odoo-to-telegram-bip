import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

from dotenv import load_dotenv


class ConfigError(RuntimeError):
    """Raised when mandatory integration configuration is missing."""


@dataclass(frozen=True)
class IntegrationConfig:
    odoo_url: str
    odoo_db: str
    odoo_user: str
    odoo_api_key: str
    telegram_bot_token: str
    poll_seconds: int
    default_delay_minutes: int
    min_delay_minutes: int
    max_delay_minutes: int
    state_file: Path
    user_map_file: Path
    log_level: str
    batch_limit: int

    @classmethod
    def from_env(cls) -> "IntegrationConfig":
        load_dotenv()

        odoo_url = _required_env("ODOO_URL")
        odoo_db = _required_env("ODOO_DB")
        odoo_user = _required_env("ODOO_USER")
        odoo_api_key = _required_env("ODOO_API_KEY")
        telegram_bot_token = _required_env("TELEGRAM_BOT_TOKEN")

        poll_seconds = _int_env(
            "INTEGRATION_POLL_SECONDS", 8, minimum=2, maximum=300
        )
        default_delay_minutes = _int_env(
            "SMART_SEND_DEFAULT_DELAY_MIN", 5, minimum=1, maximum=30
        )
        min_delay_minutes = _int_env(
            "SMART_SEND_MIN_DELAY_MIN", 1, minimum=1, maximum=30
        )
        max_delay_minutes = _int_env(
            "SMART_SEND_MAX_DELAY_MIN", 30, minimum=1, maximum=120
        )
        batch_limit = _int_env(
            "ODOO_MESSAGE_BATCH_LIMIT", 50, minimum=1, maximum=500
        )

        if min_delay_minutes > max_delay_minutes:
            raise ConfigError(
                "SMART_SEND_MIN_DELAY_MIN cannot be greater than "
                "SMART_SEND_MAX_DELAY_MIN"
            )
        if not (min_delay_minutes <= default_delay_minutes <= max_delay_minutes):
            raise ConfigError(
                "SMART_SEND_DEFAULT_DELAY_MIN must be inside min/max delay bounds"
            )

        state_file = Path(
            os.getenv("INTEGRATION_STATE_FILE", ".integration_state.json")
        ).resolve()
        user_map_file = Path(
            os.getenv("ODOO_TELEGRAM_MAP_FILE", ".odoo_telegram_users.json")
        ).resolve()

        return cls(
            odoo_url=odoo_url.rstrip("/"),
            odoo_db=odoo_db,
            odoo_user=odoo_user,
            odoo_api_key=odoo_api_key,
            telegram_bot_token=telegram_bot_token,
            poll_seconds=poll_seconds,
            default_delay_minutes=default_delay_minutes,
            min_delay_minutes=min_delay_minutes,
            max_delay_minutes=max_delay_minutes,
            state_file=state_file,
            user_map_file=user_map_file,
            log_level=os.getenv("INTEGRATION_LOG_LEVEL", "INFO").upper(),
            batch_limit=batch_limit,
        )

    def load_user_map(self) -> Dict[str, str]:
        if not self.user_map_file.exists():
            raise ConfigError(
                f"Missing user mapping file at {self.user_map_file}. "
                "Create a JSON object mapping Odoo user IDs to Telegram chat IDs."
            )
        try:
            content = json.loads(self.user_map_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(
                f"Invalid JSON in user map file: {self.user_map_file}"
            ) from exc

        if not isinstance(content, dict):
            raise ConfigError("User map JSON must be an object")

        normalized: Dict[str, str] = {}
        for key, value in content.items():
            if str(key).startswith("_"):
                continue
            if value is None:
                continue
            chat_id = _extract_chat_id(value)
            if chat_id is None:
                continue
            normalized[str(key)] = chat_id
        if not normalized:
            raise ConfigError(
                "User map JSON is empty; at least one Odoo user mapping is required"
            )
        return normalized


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if value:
        return value
    raise ConfigError(f"Missing required env var: {name}")


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got: {raw}") from exc
    if value < minimum or value > maximum:
        raise ConfigError(
            f"{name} must be between {minimum} and {maximum}, got: {value}"
        )
    return value


def _extract_chat_id(value: Any) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    if isinstance(value, dict):
        raw_chat_id = value.get("chat_id")
        if raw_chat_id is None:
            return None
        stripped = str(raw_chat_id).strip()
        return stripped or None
    return None
