from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from credits_service.shared_kernel.domain.types import MAX_BIGINT


async def seed_balance(db_engine: AsyncEngine, user_id: int, balance: int) -> None:
    # Reaching the limit through the API takes ~9e12 top-ups, so the test starts near it.
    async with db_engine.begin() as connection:
        await connection.execute(
            text("INSERT INTO billing.accounts (user_id, balance) VALUES (:user_id, :balance)"),
            {"user_id": user_id, "balance": balance},
        )
        await connection.execute(
            text("""
                INSERT INTO billing.ledger_entries (user_id, kind, amount, balance_after, reference)
                VALUES (:user_id, 'topup', :balance, :balance, 'seed')
            """),
            {"user_id": user_id, "balance": balance},
        )


async def test_topup_past_the_limit_returns_409_and_changes_nothing(
    client: AsyncClient, db_engine: AsyncEngine
) -> None:
    await seed_balance(db_engine, 1, MAX_BIGINT - 5)
    rejected = await client.post("/topup", json={"user_id": 1, "payment_id": "p1", "amount": 6})
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "BALANCE_LIMIT_EXCEEDED"
    view = (await client.get("/balance", params={"user_id": 1})).json()
    assert (view["balance"], len(view["operations"])) == (MAX_BIGINT - 5, 1)
    accepted = await client.post("/topup", json={"user_id": 1, "payment_id": "p1", "amount": 5})
    assert accepted.status_code == 200
    assert accepted.json()["balance_after"] == MAX_BIGINT


async def test_refund_past_the_limit_keeps_the_task_pending_until_retry(
    client: AsyncClient, db_engine: AsyncEngine
) -> None:
    await seed_balance(db_engine, 1, MAX_BIGINT)
    task = (await client.post("/generations", json={"user_id": 1})).json()
    payment = {"user_id": 1, "payment_id": "refill", "amount": task["cost"]}
    assert (await client.post("/topup", json=payment)).status_code == 200

    path = f"/generations/{task['id']}/complete"
    rejected = await client.post(path, json={"ok": False})
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "BALANCE_LIMIT_EXCEEDED"
    assert (await client.get("/balance", params={"user_id": 1})).json()["balance"] == MAX_BIGINT

    spent = (await client.post("/generations", json={"user_id": 1})).json()
    assert (await client.post(f"/generations/{spent['id']}/complete", json={"ok": True})).is_success
    retried = await client.post(path, json={"ok": False})
    assert retried.status_code == 200
    assert retried.json()["status"] == "failed"
    assert (await client.get("/balance", params={"user_id": 1})).json()["balance"] == MAX_BIGINT
