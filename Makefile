PYTHON=.venv/bin/python
PIP=.venv/bin/pip
IMAGE=localhost/odoo-telegram-bridge:latest

.PHONY: venv install run test build prepopulate-users

venv:
	python3 -m venv .venv

install: venv
	$(PIP) install -r requirements.txt

run:
	$(PYTHON) -m src.integration.odoo_telegram_bridge

test:
	python3 -m unittest tests/test_smart_send.py

build:
	podman build -t $(IMAGE) -f Containerfile .

prepopulate-users:
	$(PYTHON) -m src.integration.prepopulate_user_map
