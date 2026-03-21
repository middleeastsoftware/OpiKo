.PHONY: dev test test-cov lint lint-fix typecheck docker-up docker-down garage-init migrate migrate-create health validate reset serve pre-commit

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

garage-init:
	@echo "Waiting for Garage to be healthy..."
	@until docker compose exec -T garage /garage stats > /dev/null 2>&1; do sleep 1; done
	@echo "Configuring Garage layout..."
	@NODE_ID=$$(docker compose exec -T garage /garage node id -q 2>/dev/null | tr -d '\r\n'); \
	docker compose exec -T garage /garage layout assign $$NODE_ID -z dc1 -c 1G -t dev 2>/dev/null; \
	docker compose exec -T garage /garage layout apply --version 1 2>/dev/null || true
	@echo "Creating access key..."
	@docker compose exec -T garage /garage key create opiko 2>/dev/null || echo "  Key may already exist."
	@echo "Creating bucket..."
	@docker compose exec -T garage /garage bucket create opiko-documents 2>/dev/null || echo "  Bucket may already exist."
	@echo "Granting key access to bucket..."
	@docker compose exec -T garage /garage bucket allow opiko-documents --read --write --owner --key opiko 2>/dev/null || true
	@echo "Garage initialization complete."
	@echo ""
	@echo "To get your access key credentials, run:"
	@echo "  docker compose exec garage /garage key info opiko"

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
