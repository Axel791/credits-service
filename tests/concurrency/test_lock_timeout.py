from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from tests.conftest import BalanceOf, MakeClient, TopUpCall


async def test_locked_account_returns_503(
    top_up: TopUpCall, make_client: MakeClient, balance_of: BalanceOf, db_engine: AsyncEngine
) -> None:
    await top_up(user_id=1, amount=10)
    async with make_client(db_lock_timeout_ms=200) as client:
        async with db_engine.connect() as holder:
            try:
                locked = await holder.scalar(
                    text("SELECT user_id FROM billing.accounts WHERE user_id = 1 FOR UPDATE")
                )
                assert locked == 1
                busy = await client.post("/generations", json={"user_id": 1})
                assert busy.status_code == 503
                assert busy.headers["content-type"] == "application/problem+json"
                assert busy.headers["Retry-After"] == "1"
                assert busy.json()["code"] == "TEMPORARILY_BUSY"
                assert await balance_of(1) == 10
            finally:
                await holder.rollback()
        retried = await client.post("/generations", json={"user_id": 1})
        assert retried.status_code == 201
        assert retried.json()["status"] == "pending"
        assert await balance_of(1) == 0
