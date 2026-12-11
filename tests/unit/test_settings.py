import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import URL

from credits_service.bootstrap.settings import Settings
from credits_service.shared_kernel.domain.types import MAX_BIGINT
from credits_service.shared_kernel.infrastructure.postgres.db import create_engine


def _sample_url(marker: str, *, driver: str = "postgresql+asyncpg") -> str:
    return URL.create(
        driver, username="test", password=marker, host="localhost", database="example"
    ).render_as_string(hide_password=False)


def test_url_sources_and_safe_serialization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    secret_dir = tmp_path / "secrets"
    secret_dir.mkdir()
    (secret_dir / "DATABASE_URL").write_text(_sample_url("file-canary") + "\n")

    def assert_source(expected: str) -> None:
        settings = Settings(_secrets_dir=secret_dir)
        assert settings.database_url.get_secret_value() == _sample_url(expected)
        assert expected not in repr(settings)
        assert expected not in str(settings.model_dump())
        assert expected not in settings.model_dump_json()

    assert_source("file-canary")
    (tmp_path / ".env").write_text("DATABASE_URL=" + _sample_url("dotenv-canary"))
    assert_source("dotenv-canary")
    monkeypatch.setenv("DATABASE_URL", _sample_url("env-canary"))
    assert_source("env-canary")


def test_bad_url_is_hidden_in_validation_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", _sample_url("bad-url-canary", driver="other-driver"))
    with pytest.raises(ValidationError, match="postgresql") as caught:
        Settings()
    assert "bad-url-canary" not in str(caught.value)
    assert "bad-url-canary" not in repr(caught.value)
    assert "bad-url-canary" not in caught.value.json()
    assert "bad-url-canary" not in repr(caught.value.errors())


def test_production_rejects_debug(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", _sample_url("config-canary"))
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    assert Settings(_env_file=None).app_env == "prod"
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    with pytest.raises(ValidationError, match="DEBUG") as caught:
        Settings(_env_file=None)
    assert "config-canary" not in str(caught.value)
    assert "config-canary" not in caught.value.json()
    monkeypatch.setenv("APP_ENV", "local")
    assert Settings(_env_file=None).log_level == "DEBUG"


def test_production_suppresses_child_debug_and_local_allows_it() -> None:
    # Keep application logging reconfiguration isolated from pytest's capture handlers.
    program = """
import logging
import sys
from credits_service.bootstrap.logging import configure_logging

logger = logging.getLogger("credits_service.child")
logger.setLevel(logging.DEBUG)
configure_logging("INFO", app_env="prod")
logger.addHandler(logging.StreamHandler(sys.stdout))
logger.debug("prod-debug-canary")
logger.info("prod-info-canary")
configure_logging("DEBUG", app_env="local")
logger.debug("local-debug-canary")
"""
    result = subprocess.run(  # noqa: S603 -- exercise the logging config in a clean interpreter.
        [sys.executable, "-c", program], capture_output=True, text=True, check=True
    )
    assert "prod-debug-canary" not in result.stdout
    assert "prod-info-canary" in result.stdout
    assert "local-debug-canary" in result.stdout


async def test_sql_engine_hides_bind_parameters() -> None:
    engine = create_engine(
        url=_sample_url("driver-canary"),
        pool_size=1,
        max_overflow=0,
        pool_timeout_s=1,
        lock_timeout_ms=200,
        statement_timeout_ms=1000,
    )
    try:
        assert engine.sync_engine.hide_parameters
        assert not engine.echo
        assert "driver-canary" not in str(engine.url)
    finally:
        await engine.dispose()


def test_missing_url_masks_other_dotenv_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)
    marker = "unrelated-secret-canary"
    (tmp_path / ".env").write_text(f"POSTGRES_PASSWORD={marker}\nTEST_DATABASE_URL={marker}\n")
    with pytest.raises(ValidationError) as error:
        Settings()
    assert marker not in error.value.json()
    assert marker not in repr(error.value.errors())


def test_generation_cost_has_same_range_as_the_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", _sample_url("price-canary"))
    monkeypatch.setenv("GENERATION_COST", str(MAX_BIGINT))
    assert Settings().generation_cost == MAX_BIGINT
    monkeypatch.setenv("GENERATION_COST", str(MAX_BIGINT + 1))
    with pytest.raises(ValidationError, match="generation_cost"):
        Settings()
