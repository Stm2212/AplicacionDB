.PHONY: dev install lint test coverage clean docker-up docker-down smoke-test

dev:
	pip install -e ".[dev]"

lint:
	ruff check backend/ tests/ scripts/
	ruff format --check backend/ tests/ scripts/

lint-fix:
	ruff check --fix backend/ tests/ scripts/
	ruff format backend/ tests/ scripts/

test:
	pytest tests/ -v

coverage:
	pytest tests/ -v --cov=backend --cov-report=term-missing

clean:
	rm -rf .ruff_cache .pytest_cache __pycache__
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

smoke-test:
	scripts/smoke_test.sh

seed:
	docker compose exec backend python /app/scripts/seed_data.py

all: install lint test
