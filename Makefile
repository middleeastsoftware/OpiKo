.PHONY: dev test test-cov lint lint-fix typecheck docker-up docker-down migrate migrate-create health validate reset serve pre-commit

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

serve:
	uv run opiko serve

test-cov:
	uv run pytest --cov=src/opiko --cov-report=html --cov-report=term-missing
	@echo "Coverage report: open htmlcov/index.html"

lint-fix:
	uv run ruff check --fix src/ tests/
	uv run ruff format src/ tests/

pre-commit: lint typecheck test
