import asyncio

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from credits_service.shared_kernel.domain.types import MAX_BIGINT
from tests.conftest import MakeClient


async def seed_balance(db_engine: AsyncEngine, balance: int) -> None:
    async with db_engine.begin() as connection:
        await connection.execute(
            text("INSERT INTO billing.accounts (user_id,balance) VALUES (1,:balance)"),
            {"balance": balance},
        )
        await connection.execute(
            text("""
            INSERT INTO billing.ledger_entries (user_id,kind,amount,balance_after,reference)
            VALUES (1,'topup',:balance,:balance,'historical-payment')
        """),
            {"balance": balance},
        )


@pytest.mark.parametrize("first_ok", [True, False])
async def test_topups_preserve_all_pending_refunds(
    client: AsyncClient, db_engine: AsyncEngine, first_ok: bool
) -> None:
    await seed_balance(db_engine, MAX_BIGINT - 1)
    paths = []
    for _ in range(2):
        task = await client.post("/generations", json={"user_id": 1})
        assert task.status_code == 201
        paths.append(f"/generations/{task.json()['id']}/complete")
    payment = {"user_id": 1, "payment_id": "last-credit", "amount": 1}
    assert (await client.post("/topup", json=payment)).status_code == 200
    assert (await client.post("/topup", json=payment)).headers["Idempotent-Replayed"] == "true"
    extra = {**payment, "payment_id": "extra"}
    conflict = await client.post("/topup", json=extra)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "BALANCE_LIMIT_EXCEEDED"
    assert (await client.post(paths[0], json={"ok": first_ok})).status_code == 200
    assert (await client.post(paths[0], json={"ok": first_ok})).headers[
        "Idempotent-Replayed"
    ] == "true"
    assert (await client.post("/topup", json=extra)).status_code == (200 if first_ok else 409)
    assert (await client.post(paths[1], json={"ok": False})).status_code == 200
    view = (await client.get("/balance", params={"user_id": 1})).json()
    assert view["balance"] == (MAX_BIGINT - 9 if first_ok else MAX_BIGINT)


async def test_concurrent_refund_cannot_lose_headroom(
    client: AsyncClient, db_engine: AsyncEngine
) -> None:
    await seed_balance(db_engine, MAX_BIGINT)
    task = await client.post("/generations", json={"user_id": 1})
    assert task.status_code == 201
    responses = await asyncio.gather(
        client.post("/topup", json={"user_id": 1, "payment_id": "racing", "amount": 1}),
        client.post(f"/generations/{task.json()['id']}/complete", json={"ok": False}),
    )
    assert [response.status_code for response in responses] == [409, 200]
    assert (await client.get("/balance", params={"user_id": 1})).json()["balance"] == MAX_BIGINT


async def test_largest_configured_price_can_be_charged_and_refunded(
    db_engine: AsyncEngine, make_client: MakeClient
) -> None:
    await seed_balance(db_engine, MAX_BIGINT)
    async with make_client(generation_cost=MAX_BIGINT) as client:
        task = await client.post("/generations", json={"user_id": 1})
        assert task.status_code == 201
        assert task.json()["cost"] == MAX_BIGINT
        assert (await client.get("/balance", params={"user_id": 1})).json()["balance"] == 0
        response = await client.post(
            f"/generations/{task.json()['id']}/complete", json={"ok": False}
        )
        assert response.status_code == 200
        assert (await client.get("/balance", params={"user_id": 1})).json()["balance"] == MAX_BIGINT
