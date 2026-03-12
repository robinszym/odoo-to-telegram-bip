import json
import os
import xmlrpc.client
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required env var: {name}")
    return value


def _extract_chat_id(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        raw = value.get("chat_id")
        if raw is None:
            return ""
        return str(raw).strip()
    return ""


def _load_existing_map(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    content = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(content, dict):
        raise RuntimeError(f"Invalid user map JSON (expected object): {path}")
    return content


def _fetch_active_users(
    odoo_url: str,
    odoo_db: str,
    odoo_user: str,
    odoo_api_key: str,
) -> List[Dict[str, Any]]:
    common = xmlrpc.client.ServerProxy(f"{odoo_url}/xmlrpc/2/common")
    uid = common.authenticate(odoo_db, odoo_user, odoo_api_key, {})
    if not uid:
        raise RuntimeError("Odoo authentication failed")
    models = xmlrpc.client.ServerProxy(f"{odoo_url}/xmlrpc/2/object")
    users: List[Dict[str, Any]] = models.execute_kw(
        odoo_db,
        uid,
        odoo_api_key,
        "res.users",
        "search_read",
        [[["active", "=", True]]],
        {"fields": ["id", "login", "name"], "order": "id asc", "limit": 5000},
    )
    if not users:
        raise RuntimeError("No active Odoo users found")
    return users


def main() -> None:
    load_dotenv()

    odoo_url = _required_env("ODOO_URL").rstrip("/")
    odoo_db = _required_env("ODOO_DB")
    odoo_user = _required_env("ODOO_USER")
    odoo_api_key = _required_env("ODOO_API_KEY")

    map_file = Path(
        os.getenv("ODOO_TELEGRAM_MAP_FILE", ".odoo_telegram_users.json")
    ).resolve()
    existing = _load_existing_map(map_file)
    users = _fetch_active_users(odoo_url, odoo_db, odoo_user, odoo_api_key)

    generated: Dict[str, Any] = {}
    generated["_meta"] = {
        "generated_by": "src.integration.prepopulate_user_map",
        "note": "Fill each chat_id with /whoami output from Telegram.",
    }

    with_chat_id_count = 0
    for row in users:
        user_id = str(row["id"])
        existing_value = existing.get(user_id)
        chat_id = _extract_chat_id(existing_value)
        if chat_id:
            with_chat_id_count += 1

        account = str(row.get("login") or "").strip()
        display_name = str(row.get("name") or "").strip()
        if not account:
            account = display_name or f"user_{user_id}"

        result_entry: Dict[str, Any] = {}
        if isinstance(existing_value, dict):
            result_entry.update(existing_value)
        result_entry["account"] = account
        if display_name:
            result_entry["name"] = display_name
        result_entry["chat_id"] = chat_id
        generated[user_id] = result_entry

    map_file.write_text(
        json.dumps(generated, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {map_file} with {len(users)} users "
        f"({with_chat_id_count} already had chat_id values)."
    )


if __name__ == "__main__":
    main()
