from tests.conftest import run_alembic


def test_migrations_round_trip_and_match_metadata() -> None:
    run_alembic("downgrade", "base")
    run_alembic("upgrade", "head")
    assert "No new upgrade operations detected" in run_alembic("check")
