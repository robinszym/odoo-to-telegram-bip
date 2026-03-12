# Podman Service Setup

This project can run as a rootless Podman service through systemd Quadlet.

## 1) Start Podman machine (macOS)

```bash
podman machine init
podman machine start
```

Run `podman machine init` only once on first setup.

## 2) Build image

From the project root:

```bash
podman build -t localhost/odoo-telegram-bridge:latest -f Containerfile .
```

## 3) Prepare runtime config directory

```bash
mkdir -p ~/.config/odoo-telegram-bridge
cp .env ~/.config/odoo-telegram-bridge/.env
cp .odoo_telegram_users.json ~/.config/odoo-telegram-bridge/.odoo_telegram_users.json
touch ~/.config/odoo-telegram-bridge/.integration_state.json
```

## 4) Install Quadlet unit

```bash
mkdir -p ~/.config/containers/systemd
cp deploy/podman/odoo-telegram-bridge.container ~/.config/containers/systemd/
systemctl --user daemon-reload
systemctl --user enable --now odoo-telegram-bridge.service
```

## 5) Check status and logs

```bash
systemctl --user status odoo-telegram-bridge.service
journalctl --user -u odoo-telegram-bridge.service -f
```

## 6) Restart after config changes

```bash
systemctl --user restart odoo-telegram-bridge.service
```

## Notes

- The container reads settings from `~/.config/odoo-telegram-bridge/.env`.
- User mapping must exist at `~/.config/odoo-telegram-bridge/.odoo_telegram_users.json`.
- State is persisted in `~/.config/odoo-telegram-bridge/.integration_state.json`.
