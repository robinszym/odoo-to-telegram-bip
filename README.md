# Odoo -> Telegram Mention Bridge

Python service that forwards Odoo mention events via telegram, with anti-spam filter.

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
cp .odoo_telegram_users.example.json .odoo_telegram_users.json
make prepopulate-users
python -m src.integration.odoo_telegram_bridge
```

After startup, ask each user to send `/whoami` to the bot and paste their returned `chat_id` into `.odoo_telegram_users.json`.

## Features

- Telegram delivery to mapped users (`Odoo user id -> Telegram chat_id`).
- Send behavior:
  - first event immediate
  - Filter for repeated events
  - digest flush after delay window
- In telegram runtime command:
  - `/delay <minutes>` to tune debounce delay
  - `/whoami` to return caller chat ID

## Project Structure

- `src/integration/odoo_telegram_bridge.py` main service loop
- `src/integration/smart_send.py` debounce/digest logic
- `src/integration/telegram_commands.py` Telegram command parsing
- `src/config/integration_config.py` strict config and mapping loading
- `tests/test_smart_send.py` unit tests
- `Containerfile` container image definition
- `deploy/podman/odoo-telegram-bridge.container` Podman Quadlet service

## Configuration Details

Optional: pre-populate the user mapping file from active Odoo users (after `.env` is configured):

This keeps existing `chat_id` values and fills entries as:

```json
{
  "7": {
    "account": "jane.doe",
    "name": "Jane Doe",
    "chat_id": ""
  }
}
```

### Add users and mapping behavior

1. Get the Telegram `chat_id` for the target person:
   - Ask them to open a chat with the bot and send `/whoami`.
   - The bot replies with their `chat_id`.

2. Add an entry in `.odoo_telegram_users.json` where the key is the Odoo user ID:

```json
{
  "7": "123456789",
  "14": {
    "account": "optional-label",
    "chat_id": "987654321"
  }
}
```

Mapping behavior:

- Accepted value formats:
  - `"7": "123456789"` (string chat ID)
  - `"7": { "chat_id": "123456789", ... }` (object with `chat_id`)
- Keys starting with `_` are ignored (can be used for comments/metadata).
- Entries with `null`, missing `chat_id`, or blank `chat_id` are skipped.
- If no valid mappings remain after parsing, startup fails with a config error.

## Tests

```bash
python3 -m unittest tests/test_smart_send.py
```

## Podman Service

See `PODMAN_SERVICE.md` for full instructions.

## Security Notes

- Never commit `.env` or `.odoo_telegram_users.json`.
- Keep Odoo API key and Telegram bot token private.
