from datetime import datetime, timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.conftest import CreateGenerationCall, TopUpCall


@pytest.mark.parametrize("prompt", [None, "я" * 4000])
async def test_generation_charges_account_and_returns_pending_task(
    client: AsyncClient, top_up: TopUpCall, prompt: str | None
) -> None:
    await top_up(1, 20)
    response = await client.post("/generations", json={"user_id": 1, "prompt": prompt})
    assert response.status_code == 201
    task = response.json()
    assert set(task) == {"id", "user_id", "status", "cost", "created_at", "completed_at"}
    assert UUID(task["id"]).version == 4
    assert task["user_id"] == 1
    assert task["status"] == "pending"
    assert task["cost"] == 10
    assert datetime.fromisoformat(task["created_at"]).utcoffset() == timedelta(0)
    assert task["completed_at"] is None
    balance = (await client.get("/balance", params={"user_id": 1})).json()
    assert balance["balance"] == 10
    charge, topup = balance["operations"]
    assert topup["kind"] == "topup"
    assert (charge["kind"], charge["amount"], charge["reference"]) == ("charge", -10, task["id"])


@pytest.mark.parametrize("initial_balance", [0, 5])
async def test_create_generation_insufficient_credits_returns_402(
    create_generation: CreateGenerationCall,
    top_up: TopUpCall,
    db_engine: AsyncEngine,
    initial_balance: int,
) -> None:
    if initial_balance:
        await top_up(1, initial_balance)
    response = await create_generation(1)
    assert response.status_code == 402
    assert response.json()["code"] == "INSUFFICIENT_CREDITS"
    assert response.json()["detail"] == f"Balance {initial_balance}, required 10"
    async with db_engine.connect() as connection:
        generations = await connection.scalar(text("SELECT count(*) FROM generations.generations"))
        kinds = (await connection.scalars(text("SELECT kind FROM billing.ledger_entries"))).all()
        balances = (await connection.scalars(text("SELECT balance FROM billing.accounts"))).all()
    assert generations == 0
    assert kinds == (["topup"] if initial_balance else [])
    assert balances == ([initial_balance] if initial_balance else [])
