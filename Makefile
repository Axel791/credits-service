LOCAL = docker-compose --env-file .env -f docker-compose.yml -f docker-compose.local.yml
PROD_ENV_FILE ?= .env.prod
PROD = docker-compose --env-file "$(PROD_ENV_FILE)" -f docker-compose.yml -f docker-compose.prod.yml
PYTEST_ARGS ?=

.PHONY: init-local init-prod install up down prod-up prod-down logs migrate test test-local lint fmt smoke

init-local:
	@python3 scripts/init_env.py .env.example .env

init-prod:
	@python3 scripts/init_env.py .env.prod.example "$(PROD_ENV_FILE)"

install:
	poetry install

up: init-local
	$(LOCAL) up --build --wait

down:
	$(LOCAL) --profile test --profile smoke down

prod-up:
	$(PROD) up --build --wait

prod-down:
	$(PROD) down

logs:
	$(LOCAL) logs -f app

migrate:
	$(LOCAL) run --rm migrate

test: init-local
	$(LOCAL) run --rm --build tests pytest $(PYTEST_ARGS)

test-local: init-local
	$(LOCAL) run --rm --build -v "$(CURDIR)/src:/app/src:ro" -v "$(CURDIR)/tests:/app/tests:ro" -v "$(CURDIR)/migrations:/app/migrations:ro" tests pytest $(PYTEST_ARGS)

lint:
	poetry run ruff check . && poetry run ruff format --check . && poetry run mypy && poetry run lint-imports

fmt:
	poetry run ruff format . && poetry run ruff check --fix .

smoke: init-local
	$(LOCAL) run --rm --build smoke
