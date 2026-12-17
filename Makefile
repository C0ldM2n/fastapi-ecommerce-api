.PHONY: install up down obs-up obs-down migrate revision admin run worker scheduler test check

install:
	uv sync
	uv run pre-commit install

up:
	docker compose up -d --wait

# Profile services are ignored by a plain `down`, so name every profile.
down:
	docker compose --profile "*" down

obs-up:
	docker compose --profile observability up -d --wait

# Keeps postgres and redis running; `make down` removes everything, profile services included.
obs-down:
	docker compose rm --stop --force --volumes otel-collector tempo loki prometheus grafana

migrate:
	uv run alembic upgrade head

revision:
	uv run alembic revision --autogenerate -m "$(m)"

admin:
	uv run python -m ecommerce.cli create-admin "$(email)"

# Linux needs `make run BIND_HOST=0.0.0.0` for the Prometheus scrape; that exposes the dev server and /metrics to the LAN.
# APP_PORT must match the one compose got: make does not read .env, so pass it here too.
BIND_HOST ?= 127.0.0.1
APP_PORT ?= 8000

run:
	uv run fastapi dev src/ecommerce/main.py --host $(BIND_HOST) --port $(APP_PORT)

worker:
	uv run taskiq worker ecommerce.core.tasks:broker ecommerce.modules.orders.tasks

# Run exactly one: every instance would publish each task.
scheduler:
	uv run taskiq scheduler ecommerce.core.tasks:scheduler ecommerce.modules.orders.tasks

test:
	uv run pytest --cov

check:
	uv run pre-commit run --all-files
