from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from credits_service.modules.billing.domain.models import OperationKind
from credits_service.modules.billing.infrastructure.repositories import (
    SqlAlchemyAccountRepository,
    SqlAlchemyLedgerRepository,
)


async def test_get_or_create_locks_one_account(db_engine: AsyncEngine) -> None:
    async with AsyncSession(db_engine) as session, session.begin():
        accounts = SqlAlchemyAccountRepository(session)
        assert await accounts.get_for_update(7) is None
        first = await accounts.get_or_create_for_update(7)
        second = await accounts.get_or_create_for_update(7)
        assert first.user_id == second.user_id == 7
        assert first.balance == second.balance == 0
        assert await session.scalar(text("SELECT count(*) FROM billing.accounts")) == 1


async def test_saved_entries_preserve_values_and_order(db_engine: AsyncEngine) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    async with AsyncSession(db_engine) as session, session.begin():
        accounts = SqlAlchemyAccountRepository(session)
        account = await accounts.get_or_create_for_update(7)
        topup = account.top_up(payment_id="first", amount=12, now=now)
        charge = account.charge(amount=4, reference="second", now=now)
        first, second = await accounts.save(account)
        assert 0 < first.id < second.id
        for saved, draft in ((first, topup), (second, charge)):
            assert saved.model_dump(exclude={"id"}) == draft.model_dump()
    async with AsyncSession(db_engine) as session:
        ledger = SqlAlchemyLedgerRepository(session)
        assert await ledger.find(OperationKind.TOPUP, "unknown") is None
        stored = await ledger.find(OperationKind.CHARGE, "second")
        assert stored is not None
        assert stored.model_dump() == second.model_dump()
        assert stored.created_at.utcoffset() == now.utcoffset()
