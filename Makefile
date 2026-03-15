.PHONY: dev test lint typecheck docker-up docker-down migrate migrate-create health validate reset

dev:
	uv sync

test:
	uv run pytest

lint:
	uv run ruff check src/ tests/
	uv run ruff format --check src/ tests/

typecheck:
	uv run mypy src/

docker-up:
	docker compose up -d

docker-down:
	docker compose down

migrate:
	uv run alembic upgrade head

migrate-create:
	@read -p "Migration message: " msg; \
	uv run alembic revision --autogenerate -m "$$msg"

health:
	uv run opiko health

validate:
	uv run opiko ingest validate

reset:
	uv run opiko ingest reset --confirm
