import pytest

from tests import conftest


def test_database_tests_never_fall_back_to_the_application_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://application/main")
    with pytest.raises(pytest.UsageError, match="Set TEST_DATABASE_URL"):
        conftest.get_test_database_url()
