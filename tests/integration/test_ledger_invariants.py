import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from tests.conftest import TopUpCall, assert_database_invariants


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


@pytest.mark.parametrize("corruption", ["missing", "extra", "wrong_owner"])
async def test_reservations_match_pending_generations(
    db_engine: AsyncEngine, corruption: str, top_up: TopUpCall, client: AsyncClient
) -> None:
    await top_up(1, 10)
    await top_up(2, 1)
    created = await client.post("/generations", json={"user_id": 1})
    assert created.status_code == 201
    generation_id = created.json()["id"]
    if corruption == "extra":
        completed = await client.post(f"/generations/{generation_id}/complete", json={"ok": True})
        assert completed.status_code == 200
    async with db_engine.connect() as connection:
        await assert_database_invariants(connection, require_generation_references=True)
        if corruption == "missing":
            await connection.execute(text("DELETE FROM billing.refund_reservations"))
        elif corruption == "wrong_owner":
            await connection.execute(text("UPDATE billing.refund_reservations SET user_id = 2"))
        else:
            await connection.execute(
                text("""
                    INSERT INTO billing.refund_reservations (charge_id, user_id)
                    SELECT id, user_id FROM billing.ledger_entries WHERE kind = 'charge'
                """)
            )
        with pytest.raises(AssertionError, match="Pending generation reservation mismatch"):
            await assert_database_invariants(connection, require_generation_references=True)
