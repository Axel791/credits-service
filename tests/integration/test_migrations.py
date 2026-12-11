import asyncio

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from credits_service.shared_kernel.domain.types import MAX_BIGINT
from tests.conftest import TopUpCall, run_alembic


def test_migrations_round_trip_and_match_metadata() -> None:
    run_alembic("downgrade", "base")
    run_alembic("upgrade", "head")
    assert "No new upgrade operations detected" in run_alembic("check")


async def test_upgrade_restores_only_pending_reservations(
    client: AsyncClient, db_engine: AsyncEngine, top_up: TopUpCall
) -> None:
    await top_up(1, 30)
    tasks = []
    for _ in range(3):
        response = await client.post("/generations", json={"user_id": 1})
        assert response.status_code == 201
        tasks.append(response.json()["id"])
    for task_id, ok in zip(tasks[1:], (True, False), strict=True):
        assert (
            await client.post(f"/generations/{task_id}/complete", json={"ok": ok})
        ).status_code == 200

    await asyncio.to_thread(run_alembic, "downgrade", "0002")
    await asyncio.to_thread(run_alembic, "upgrade", "head")
    async with db_engine.connect() as connection:
        reservations = await connection.execute(
            text("""
            SELECT c.reference, r.user_id FROM billing.refund_reservations r
            JOIN billing.ledger_entries c ON c.id=r.charge_id
        """)
        )
        assert reservations.all() == [(tasks[0], 1)]
    assert (
        await client.post(f"/generations/{tasks[0]}/complete", json={"ok": False})
    ).status_code == 200
    assert (await client.get("/balance", params={"user_id": 1})).json()["balance"] == 20


async def test_upgrade_refuses_unrepresentable_legacy_obligations(
    client: AsyncClient, db_engine: AsyncEngine, top_up: TopUpCall
) -> None:
    await top_up(1, 10)
    task = await client.post("/generations", json={"user_id": 1})
    assert task.status_code == 201
    await asyncio.to_thread(run_alembic, "downgrade", "0002")
    try:
        async with db_engine.begin() as conn:
            await conn.execute(
                text("UPDATE billing.accounts SET balance=:v WHERE user_id=1"), {"v": MAX_BIGINT}
            )
            await conn.execute(
                text("""
                INSERT INTO billing.ledger_entries (kind,user_id,reference,amount,balance_after)
                VALUES ('topup',1,'legacy-import',:v,:v)
            """),
                {"v": MAX_BIGINT},
            )
        with pytest.raises(AssertionError, match="Pending refunds exceed account capacity"):
            await asyncio.to_thread(run_alembic, "upgrade", "head")
        async with db_engine.connect() as conn:
            assert await conn.scalar(text("SELECT version_num FROM alembic_version")) == "0002"
            assert (
                await conn.scalar(text("SELECT to_regclass('billing.refund_reservations')")) is None
            )
    finally:
        async with db_engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM billing.ledger_entries WHERE reference='legacy-import'")
            )
            await conn.execute(text("UPDATE billing.accounts SET balance=0 WHERE user_id=1"))
        await asyncio.to_thread(run_alembic, "upgrade", "head")
