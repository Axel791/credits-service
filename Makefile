.PHONY: install up down logs migrate test test-local lint fmt smoke

install:
	poetry install

up:
	docker compose up --build -d

down:
	docker compose --profile test down -v

logs:
	docker compose logs -f app

migrate:
	docker compose run --rm migrate

test:
	docker compose --profile test run --rm --build tests

test-local:
	docker compose --profile test up -d --wait db-test && poetry run pytest

lint:
	poetry run ruff check . && poetry run ruff format --check . && poetry run mypy && poetry run lint-imports

fmt:
	poetry run ruff format . && poetry run ruff check --fix .

smoke:
	./scripts/smoke.sh
