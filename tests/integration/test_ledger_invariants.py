import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from tests.conftest import assert_database_invariants


async def _deposit(connection: AsyncConnection) -> None:
    await connection.execute(text("INSERT INTO billing.accounts (user_id, balance) VALUES (1, 10)"))
    await connection.execute(
        text("""
            INSERT INTO billing.ledger_entries (user_id, kind, amount, balance_after, reference)
            VALUES (1, 'topup', 10, 10, 'deposit')
        """)
    )


async def test_wrong_intermediate_balance_fails_with_matching_final_sum(
    db_engine: AsyncEngine,
) -> None:
    async with db_engine.connect() as connection:
        await _deposit(connection)
        await connection.execute(text("UPDATE billing.ledger_entries SET balance_after = 9"))
        await connection.execute(
            text("""
                INSERT INTO billing.ledger_entries (user_id, kind, amount, balance_after, reference)
                VALUES (1, 'topup', 5, 15, 'second')
            """)
        )
        await connection.execute(text("UPDATE billing.accounts SET balance = 15"))
        with pytest.raises(AssertionError, match="Ledger running balance mismatch"):
            await assert_database_invariants(connection, require_generation_references=False)


@pytest.mark.parametrize(("kind", "amount"), [("charge", -1), ("refund", 1)])
async def test_unlinked_operations_fail_in_generation_flows(
    db_engine: AsyncEngine, kind: str, amount: int
) -> None:
    async with db_engine.connect() as connection:
        await _deposit(connection)
        await connection.execute(
            text("""
                INSERT INTO billing.ledger_entries (user_id, kind, amount, balance_after, reference)
                VALUES (1, :kind, :amount, :balance, 'standalone')
            """),
            {"kind": kind, "amount": amount, "balance": 10 + amount},
        )
        await connection.execute(
            text("UPDATE billing.accounts SET balance = :balance"), {"balance": 10 + amount}
        )
        await assert_database_invariants(connection, require_generation_references=False)
        with pytest.raises(AssertionError, match="Ledger operation without generation"):
            await assert_database_invariants(connection, require_generation_references=True)
