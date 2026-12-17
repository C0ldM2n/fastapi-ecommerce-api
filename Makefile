.PHONY: install up down obs-up obs-down migrate revision admin run worker scheduler test check

install:
	uv sync
	uv run pre-commit install

up:
	docker compose up -d --wait

# Profile services are ignored by a plain `down`, so name every profile.
down:
	docker compose --profile "*" down

# Everything `make up` starts, plus the collector, Tempo, Loki, Prometheus and Grafana.
obs-up:
	docker compose --profile observability up -d --wait

# Removes only the observability containers; postgres and redis keep running.
obs-down:
	docker compose rm --stop --force --volumes otel-collector tempo loki prometheus grafana

migrate:
	uv run alembic upgrade head

revision:
	uv run alembic revision --autogenerate -m "$(m)"

admin:
	uv run python -m ecommerce.cli create-admin "$(email)"

run:
	uv run fastapi dev src/ecommerce/main.py

worker:
	uv run taskiq worker ecommerce.core.tasks:broker ecommerce.modules.orders.tasks

# Run exactly one: every instance would publish each task.
scheduler:
	uv run taskiq scheduler ecommerce.core.tasks:scheduler ecommerce.modules.orders.tasks

test:
	uv run pytest --cov

check:
	uv run pre-commit run --all-files
