COMPOSE = docker compose
PROD = docker compose -f docker-compose.yml -f docker-compose.prod.yml --env-file .env.prod
PYTEST_ARGS ?=

.PHONY: install up down logs migrate test test-local smoke lint fmt prod-up prod-down

install:
	poetry install

up:
	$(COMPOSE) up --build --wait

down:
	$(COMPOSE) --profile test --profile smoke down

logs:
	$(COMPOSE) logs -f app

migrate:
	$(COMPOSE) run --rm --build migrate

test:
	$(COMPOSE) run --rm --build tests pytest $(PYTEST_ARGS)

test-local:
	$(COMPOSE) run --rm --build -v "$(CURDIR)/src:/app/src:ro" -v "$(CURDIR)/tests:/app/tests:ro" -v "$(CURDIR)/migrations:/app/migrations:ro" tests pytest $(PYTEST_ARGS)

smoke:
	$(COMPOSE) run --rm --build smoke

lint:
	poetry run ruff check . && poetry run ruff format --check . && poetry run mypy && poetry run lint-imports

fmt:
	poetry run ruff format . && poetry run ruff check --fix .

prod-up:
	$(PROD) up --build --wait

prod-down:
	$(PROD) down
