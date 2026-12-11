# syntax=docker/dockerfile:1
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

FROM base AS builder
ARG POETRY_VERSION=2.4.1
ENV POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=1
RUN pip install "poetry==${POETRY_VERSION}"
COPY pyproject.toml poetry.lock README.md ./
RUN poetry install --only main --no-root
COPY src ./src
RUN poetry install --only main

FROM builder AS test
RUN poetry install --with dev
COPY migrations ./migrations
COPY tests ./tests
COPY scripts ./scripts
ENV PATH="/app/.venv/bin:${PATH}"
CMD ["pytest"]

FROM alpine:3.24 AS smoke
RUN apk add --no-cache bash curl
COPY scripts/smoke.sh /usr/local/bin/credits-smoke
USER nobody
CMD ["/usr/local/bin/credits-smoke"]

FROM base AS runtime
RUN groupadd --system app && useradd --system --gid app --uid 10001 --no-create-home app
COPY --from=builder /app/.venv /app/.venv
COPY pyproject.toml ./
COPY src ./src
COPY migrations ./migrations
COPY scripts/migrate.py ./scripts/migrate.py
COPY scripts/container_entrypoint.sh /usr/local/bin/credits-entrypoint
ENV PATH="/app/.venv/bin:${PATH}"
USER app
ENTRYPOINT ["/bin/sh", "/usr/local/bin/credits-entrypoint"]
CMD ["gunicorn", "credits_service.main:app", "--worker-class", "uvicorn_worker.UvicornWorker", "--access-logfile", "-"]
