import asyncio
from collections import Counter

from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.conftest import BalanceOf, TopUpCall


async def test_parallel_charges_never_overdraw(
    client: AsyncClient, top_up: TopUpCall, balance_of: BalanceOf, db_engine: AsyncEngine
) -> None:
    await top_up(user_id=1, amount=50)
    responses = await asyncio.gather(
        *(client.post("/generations", json={"user_id": 1}) for _ in range(20))
    )

    assert Counter(response.status_code for response in responses) == {201: 5, 402: 15}
    assert await balance_of(1) == 0
    successful_ids = {
        response.json()["id"] for response in responses if response.status_code == 201
    }
    assert len(successful_ids) == 5
    async with db_engine.connect() as conn:
        generations = await conn.scalars(text("SELECT id::text FROM generations.generations"))
        charges = await conn.scalars(
            text("SELECT reference FROM billing.ledger_entries WHERE kind = 'charge'")
        )
        assert Counter(generations) == Counter(successful_ids)
        assert Counter(charges) == Counter(successful_ids)
