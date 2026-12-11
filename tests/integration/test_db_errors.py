import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from credits_service.shared_kernel.infrastructure.postgres.db_errors import (
    constraint_name_of,
    is_transient,
    sqlstate_of,
)
from tests.conftest import TopUpCall


async def test_unique_violation_exposes_constraint_name(
    db_engine: AsyncEngine, top_up: TopUpCall
) -> None:
    await top_up(1, 10, "existing")
    async with db_engine.connect() as connection:
        with pytest.raises(IntegrityError) as caught:
            await connection.execute(
                text("""
                INSERT INTO billing.ledger_entries (user_id, kind, reference, amount, balance_after)
                VALUES (1, 'topup', 'existing', 10, 10)
            """)
            )
    assert sqlstate_of(caught.value) == "23505"
    assert constraint_name_of(caught.value) == "uq_ledger_entries_kind_reference"
    assert not is_transient(caught.value)


async def test_real_lock_timeout_is_transient(db_engine: AsyncEngine, top_up: TopUpCall) -> None:
    await top_up(5, 10)
    lock = text("SELECT balance FROM billing.accounts WHERE user_id = 5 FOR UPDATE")
    async with db_engine.connect() as holder, db_engine.connect() as contender:
        await holder.execute(lock)
        await contender.execute(text("SET LOCAL lock_timeout='100ms'"))
        with pytest.raises(DBAPIError) as caught:
            await contender.execute(lock)
    assert sqlstate_of(caught.value) == "55P03"
    assert is_transient(caught.value)
