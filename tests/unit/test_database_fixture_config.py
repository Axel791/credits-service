from pathlib import Path

import pytest

from tests import conftest


def test_database_tests_never_fall_back_to_the_application_url(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://application/main")
    monkeypatch.setattr(conftest, "TEST_DATABASE_URL_FILE", tmp_path / "TEST_DATABASE_URL")
    with pytest.raises(pytest.UsageError, match="Set TEST_DATABASE_URL"):
        conftest.get_test_database_url()


def test_database_tests_prefer_environment_to_mounted_secret(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret = tmp_path / "TEST_DATABASE_URL"
    mounted_url = "postgresql+asyncpg://fixture/file"
    env_url = "postgresql+asyncpg://fixture/environment"
    secret.write_text(mounted_url + "\n", encoding="utf-8")
    monkeypatch.setattr(conftest, "TEST_DATABASE_URL_FILE", secret)
    monkeypatch.setenv("TEST_DATABASE_URL", env_url)
    assert conftest.get_test_database_url().get_secret_value() == env_url
    monkeypatch.delenv("TEST_DATABASE_URL")
    assert conftest.get_test_database_url().get_secret_value() == mounted_url
