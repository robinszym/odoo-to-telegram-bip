---
name: odoo-telegram-install-run
description: Explains, configures, runs, and troubleshoots the Odoo to Telegram mention bridge in this repository. Use when a user asks how the repo works, needs setup/run help (local or Podman), wants to manage Odoo user to Telegram chat mappings, or needs debugging guidance.
---

# Odoo Telegram Repository Guide

## Purpose

Bridge Odoo mentions to Telegram with anti-spam smart-send behavior.

Core flow:
1. Poll Odoo `mail.message` via XML-RPC.
2. Resolve mentioned Odoo users.
3. Map Odoo user IDs to Telegram `chat_id` values.
4. Send immediate/debounced Telegram notifications.
5. Persist checkpoint state in `.integration_state.json`.

## Use This Skill When

- User asks what this repository does or how it is structured.
- User asks for setup, run, restart, or Podman service commands.
- User asks to configure `.env` or `.odoo_telegram_users.json`.
- User asks to pre-populate mapping from Odoo users.
- User asks why notifications are not delivered.

## Key Files

- `README.md` user-facing quickstart and behavior notes.
- `src/integration/odoo_telegram_bridge.py` main runtime loop and integrations.
- `src/integration/smart_send.py` debouncing/digest logic.
- `src/integration/telegram_commands.py` `/whoami` and `/delay` parsing.
- `src/integration/prepopulate_user_map.py` generate mapping entries from Odoo users.
- `src/config/integration_config.py` strict env parsing and mapping normalization.
- `tests/test_smart_send.py` unit tests.
- `PODMAN_SERVICE.md` rootless Podman service setup.
- `deploy/podman/odoo-telegram-bridge.container` Quadlet unit.

## Required Configuration

Required env vars (`.env`):
- `ODOO_URL`
- `ODOO_DB`
- `ODOO_USER`
- `ODOO_API_KEY`
- `TELEGRAM_BOT_TOKEN`

Optional env vars:
- `INTEGRATION_POLL_SECONDS`
- `SMART_SEND_DEFAULT_DELAY_MIN`
- `SMART_SEND_MIN_DELAY_MIN`
- `SMART_SEND_MAX_DELAY_MIN`
- `ODOO_MESSAGE_BATCH_LIMIT`
- `ODOO_TELEGRAM_MAP_FILE`
- `INTEGRATION_STATE_FILE`
- `INTEGRATION_LOG_LEVEL`

Sensitive data rules:
- Never print real secrets from `.env`.
- Never commit `.env`, `.odoo_telegram_users.json`, `.integration_state.json`.

## Mapping Format

File: `.odoo_telegram_users.json`

Accepted entry formats:
- `"7": "123456789"`
- `"7": { "chat_id": "123456789", "account": "...", "name": "..." }`

Behavior:
- Keys beginning with `_` are ignored.
- `null`, blank, or missing `chat_id` entries are skipped.
- Startup fails if no valid mappings remain.

## Recommended Workflow

### Local Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
cp .odoo_telegram_users.example.json .odoo_telegram_users.json
make prepopulate-users
python -m src.integration.odoo_telegram_bridge
```

### Pre-populate Odoo Users

```bash
make prepopulate-users
```

This reads active Odoo users and writes mapping entries with:
- `account` from Odoo `login`
- `name` from Odoo display name
- existing `chat_id` preserved when present
- empty `chat_id` when unknown

### Chat ID Enrollment

1. User sends `/whoami` to the bot.
2. Bridge replies with `Your chat_id is: <id>`.
3. Put that `chat_id` into the matching Odoo user ID in `.odoo_telegram_users.json`.
4. Restart bridge if needed.

### Podman Service (when requested)

Follow `PODMAN_SERVICE.md`. First setup requires:
1. Start Podman machine (macOS).
2. Build image.
3. Copy `.env` and mapping/state files to `~/.config/odoo-telegram-bridge/`.
4. Install and enable Quadlet service.

## Troubleshooting

### No Telegram notifications

- Confirm process/service is running.
- Confirm target Odoo user has a non-empty `chat_id` mapping.
- Confirm mention actually targets that Odoo user.
- Check logs for skipped mapping warnings.

### Telegram `getUpdates` 409 conflict

- More than one consumer is polling the same bot token.
- Stop duplicate local/service instances and keep one poller.

### Odoo auth or fetch failure

- Re-check `.env` values and API key.
- Verify Odoo URL/db/user can authenticate via XML-RPC.

### Mapping file errors

- Ensure JSON object syntax is valid.
- Ensure at least one usable `chat_id` exists before run.

## Validation Commands

```bash
python3 -m unittest tests/test_smart_send.py
python3 -m py_compile src/integration/prepopulate_user_map.py
```

## Assistant Response Expectations

- Start with status first: healthy/unhealthy, running/not running.
- Provide exact next command(s), minimal but actionable.
- Confirm file paths changed and why.
- When updating mappings, confirm which Odoo user IDs were touched.
