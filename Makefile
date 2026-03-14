.PHONY: dev test lint typecheck docker-up docker-down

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
