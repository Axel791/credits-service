import asyncio
from collections import Counter

from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from tests.conftest import MakeClient


async def test_parallel_topups_same_payment_id_credit_once(client: AsyncClient) -> None:
    payload = {"user_id": 17, "payment_id": "shared", "amount": 13}
    responses = await asyncio.gather(*(client.post("/topup", json=payload) for _ in range(10)))
    assert all(r.status_code == 200 for r in responses)
    assert len({r.content for r in responses}) == 1
    assert Counter(r.headers.get("Idempotent-Replayed") for r in responses) == {None: 1, "true": 9}
    response = await client.get("/balance", params={"user_id": 17})
    assert response.status_code == 200
    balance = response.json()
    assert balance["balance"] == 13
    (entry,) = balance["operations"]
    assert (entry["kind"], entry["amount"], entry["reference"]) == ("topup", 13, "shared")
    assert responses[0].json()["operation_id"] == entry["id"]


async def _release_after_two_inserts_are_waiting(gate: AsyncConnection) -> None:
    waiting_inserts = text("""
        SELECT count(*) FROM pg_locks
        WHERE relation = 'billing.ledger_entries'::regclass
          AND mode = 'RowExclusiveLock' AND NOT granted
    """)
    try:
        async with asyncio.timeout(10):
            # PostgreSQL exposes lock waiters through pg_locks, without a notification event.
            while (await gate.execute(waiting_inserts)).scalar_one() < 2:  # noqa: ASYNC110 -- polling pg_locks is the only signal
                await asyncio.sleep(0.01)
    finally:
        await gate.rollback()


async def test_same_payment_id_for_two_users_one_wins(
    client: AsyncClient, db_engine: AsyncEngine, make_client: MakeClient
) -> None:
    async with (
        db_engine.connect() as gate,
        make_client(db_lock_timeout_ms=15000, db_statement_timeout_ms=20000) as contenders,
    ):
        # Allow both payment lookups, then release the competing ledger inserts together.
        await gate.execute(text("LOCK TABLE billing.ledger_entries IN SHARE MODE"))
        _, first, second = await asyncio.gather(
            _release_after_two_inserts_are_waiting(gate),
            contenders.post("/topup", json={"user_id": 1, "payment_id": "race", "amount": 19}),
            contenders.post("/topup", json={"user_id": 2, "payment_id": "race", "amount": 19}),
        )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    for user_id, response in [(1, first), (2, second)]:
        assert "Idempotent-Replayed" not in response.headers
        balance_response = await client.get("/balance", params={"user_id": user_id})
        assert balance_response.status_code == 200
        balance = balance_response.json()
        if response.status_code == 200:
            assert response.json()["user_id"] == user_id
            assert balance["balance"] == 19
            (entry,) = balance["operations"]
            assert (entry["kind"], entry["reference"], entry["amount"]) == ("topup", "race", 19)
        else:
            assert response.json()["code"] == "PAYMENT_ID_CONFLICT"
            assert balance["balance"] == 0
            assert balance["operations"] == []
    async with db_engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM billing.accounts")) == 1


async def test_parallel_first_topups_create_account_once(
    client: AsyncClient, db_engine: AsyncEngine
) -> None:
    responses = await asyncio.gather(
        *(
            client.post("/topup", json={"user_id": 5, "payment_id": f"pay-{i}", "amount": i})
            for i in range(1, 11)
        )
    )
    assert all(r.status_code == 200 for r in responses)
    assert all("Idempotent-Replayed" not in r.headers for r in responses)
    assert len({r.json()["operation_id"] for r in responses}) == 10
    response = await client.get("/balance", params={"user_id": 5})
    assert response.status_code == 200
    balance = response.json()
    assert balance["balance"] == sum(range(1, 11))
    assert sorted((op["amount"], op["reference"]) for op in balance["operations"]) == [
        (i, f"pay-{i}") for i in range(1, 11)
    ]
    async with db_engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM billing.accounts")) == 1
