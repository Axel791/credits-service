from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from credits_service.modules.billing.application.queries import GetBalance
from credits_service.modules.billing.infrastructure.postgres.balance_reader import (
    SqlAlchemyBalanceReader,
)
from credits_service.modules.billing.infrastructure.postgres.repositories import (
    SqlAlchemyAccountRepository,
)


async def test_balance_uses_a_read_only_snapshot(db_engine: AsyncEngine) -> None:
    async with AsyncSession(db_engine) as session:
        await SqlAlchemyBalanceReader(session).read(GetBalance(user_id=1, limit=1, cursor=None))
        assert await session.scalar(text("SHOW transaction_isolation")) == "repeatable read"
        assert await session.scalar(text("SHOW transaction_read_only")) == "on"


async def test_returned_connection_accepts_writes(db_engine: AsyncEngine) -> None:
    engine = create_async_engine(db_engine.url, pool_size=1, max_overflow=0)
    try:
        async with AsyncSession(engine) as session:
            await SqlAlchemyBalanceReader(session).read(GetBalance(user_id=1, limit=1, cursor=None))
            pid = await session.scalar(text("SELECT pg_backend_pid()"))
        async with AsyncSession(engine) as session, session.begin():
            assert await session.scalar(text("SELECT pg_backend_pid()")) == pid
            assert await session.scalar(text("SHOW transaction_isolation")) == "read committed"
            assert await session.scalar(text("SHOW transaction_read_only")) == "off"
            accounts = SqlAlchemyAccountRepository(session)
            account = await accounts.get_or_create_for_update(1)
            account.top_up(payment_id="after-read", amount=1, now=datetime.now(UTC))
            (entry,) = await accounts.save(account)
            assert entry.balance_after == 1
    finally:
        await engine.dispose()
