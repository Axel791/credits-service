"""Behaviour every AccountRepository implementation must share.

A new storage (an HTTP or gRPC client, for example) joins the parametrization below
and must pass the same tests as PostgreSQL and the in-memory fake.
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from credits_service.modules.billing.domain.errors import DuplicateLedgerEntry
from credits_service.modules.billing.domain.models import OperationKind
from credits_service.modules.billing.domain.repositories import AccountRepository
from credits_service.modules.billing.infrastructure.postgres.repositories import (
    SqlAlchemyAccountRepository,
)
from tests.fakes import InMemoryAccountRepository

NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest_asyncio.fixture(params=["memory", "postgres"])
async def accounts(
    request: pytest.FixtureRequest, db_engine: AsyncEngine
) -> AsyncIterator[AccountRepository]:
    if request.param == "memory":
        yield InMemoryAccountRepository()
        return
    async with AsyncSession(db_engine) as session:
        yield SqlAlchemyAccountRepository(session)
        await session.rollback()


async def test_unknown_account_and_entry_are_absent(accounts: AccountRepository) -> None:
    assert await accounts.get_for_update(7) is None
    assert await accounts.find_entry(OperationKind.TOPUP, "unknown") is None


async def test_new_account_starts_empty(accounts: AccountRepository) -> None:
    first = await accounts.get_or_create_for_update(7)
    second = await accounts.get_or_create_for_update(7)
    assert (first.user_id, first.balance) == (second.user_id, second.balance) == (7, 0)


async def test_save_stores_balance_and_entries_in_order(accounts: AccountRepository) -> None:
    account = await accounts.get_or_create_for_update(7)
    topup = account.top_up(payment_id="first", amount=12, now=NOW)
    charge = account.charge(amount=4, reference="second", now=NOW)
    first, second = await accounts.save(account)
    assert 0 < first.id < second.id
    assert first.model_dump(exclude={"id"}) == topup.model_dump()
    assert second.model_dump(exclude={"id"}) == charge.model_dump()
    assert await accounts.find_entry(OperationKind.CHARGE, "second") == second
    stored = await accounts.get_for_update(7)
    assert stored is not None
    assert stored.balance == 8


async def test_save_without_changes_writes_nothing(accounts: AccountRepository) -> None:
    account = await accounts.get_or_create_for_update(7)
    assert await accounts.save(account) == []


async def test_reference_is_unique_per_kind(accounts: AccountRepository) -> None:
    account = await accounts.get_or_create_for_update(7)
    account.top_up(payment_id="job", amount=5, now=NOW)
    account.charge(amount=5, reference="job", now=NOW)
    await accounts.save(account)
    charge = await accounts.find_entry(OperationKind.CHARGE, "job")
    assert charge is not None
    account.refund(charge=charge, now=NOW)
    (refund,) = await accounts.save(account)
    assert refund.kind is OperationKind.REFUND
    account.top_up(payment_id="job", amount=1, now=NOW)
    with pytest.raises(DuplicateLedgerEntry):
        await accounts.save(account)
