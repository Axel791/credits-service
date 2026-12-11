from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from credits_service.modules.billing.domain.models import OperationKind
from credits_service.modules.billing.infrastructure.postgres.repositories import (
    SqlAlchemyAccountRepository,
)
from credits_service.modules.generations.domain.models import Generation, GenerationStatus
from credits_service.modules.generations.infrastructure.postgres.repositories import (
    SqlAlchemyGenerationRepository,
)
from tests.conftest import TopUpCall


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
        accounts = SqlAlchemyAccountRepository(session)
        assert await accounts.find_entry(OperationKind.TOPUP, "unknown") is None
        stored = await accounts.find_entry(OperationKind.CHARGE, "second")
        assert stored is not None
        assert stored.model_dump() == second.model_dump()
        assert stored.created_at.utcoffset() == now.utcoffset()


async def test_generation_round_trip_and_completion(db_engine: AsyncEngine) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    generation = Generation.create(user_id=7, cost=3, prompt="Привет!\n Вторая строка.", now=now)
    async with AsyncSession(db_engine) as session, session.begin():
        accounts = SqlAlchemyAccountRepository(session)
        account = await accounts.get_or_create_for_update(generation.user_id)
        account.top_up(amount=3, payment_id="round-trip", now=now)
        account.charge(amount=generation.cost, reference=str(generation.id), now=now)
        await accounts.save(account)
        await SqlAlchemyGenerationRepository(session).add(generation)
    async with AsyncSession(db_engine) as session, session.begin():
        generations = SqlAlchemyGenerationRepository(session)
        assert await generations.get_for_update(uuid4()) is None
        stored = await generations.get_for_update(generation.id)
        assert stored is not None
        assert stored.model_dump() == generation.model_dump()
        assert stored.status is GenerationStatus.PENDING
        stored.complete(ok=True, now=now + timedelta(minutes=1))
        await generations.save(stored)
    async with AsyncSession(db_engine) as session:
        completed = await SqlAlchemyGenerationRepository(session).get_for_update(generation.id)
        assert completed is not None
        assert completed.status is GenerationStatus.DONE
        assert completed.model_dump() == stored.model_dump()


async def test_save_without_changes_preserves_the_account_row(
    db_engine: AsyncEngine, top_up: TopUpCall
) -> None:
    await top_up(7, 20, "baseline")
    version = text("SELECT xmin::text FROM billing.accounts WHERE user_id = 7")
    async with AsyncSession(db_engine) as session, session.begin():
        accounts = SqlAlchemyAccountRepository(session)
        account = await accounts.get_for_update(7)
        assert account is not None
        before = await session.scalar(version)
        assert await accounts.save(account) == []
        assert await session.scalar(version) == before
