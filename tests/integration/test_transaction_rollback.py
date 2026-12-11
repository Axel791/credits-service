from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from credits_service.modules.billing.domain.errors import DuplicateLedgerEntry
from credits_service.modules.billing.infrastructure.repositories import SqlAlchemyAccountRepository
from credits_service.shared_kernel.infrastructure.db_errors import constraint_name_of, sqlstate_of
from credits_service.shared_kernel.infrastructure.uow import SqlAlchemyUnitOfWork
from tests.conftest import TopUpCall


async def test_duplicate_second_draft_rolls_back_balance_and_first_insert(
    db_engine: AsyncEngine, top_up: TopUpCall
) -> None:
    await top_up(71, 15, "settled")
    account_rows = text("SELECT * FROM billing.accounts ORDER BY user_id")
    ledger_rows = text("SELECT * FROM billing.ledger_entries ORDER BY id")
    async with db_engine.connect() as connection:
        initial_accounts = (await connection.execute(account_rows)).all()
        initial_ledger = (await connection.execute(ledger_rows)).all()

    async with AsyncSession(db_engine) as session:
        with pytest.raises(DuplicateLedgerEntry) as caught:
            await _apply_two_topups(session)
        assert not session.in_transaction()

    cause = caught.value.__cause__
    assert isinstance(cause, IntegrityError)
    assert sqlstate_of(cause) == "23505"
    assert constraint_name_of(cause) == "uq_ledger_entries_kind_reference"
    async with db_engine.connect() as connection:
        assert (await connection.execute(account_rows)).all() == initial_accounts
        assert (await connection.execute(ledger_rows)).all() == initial_ledger


async def _apply_two_topups(session: AsyncSession) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    accounts = SqlAlchemyAccountRepository(session)
    async with SqlAlchemyUnitOfWork(session) as uow:
        account = await accounts.get_for_update(71)
        assert account is not None
        account.top_up(payment_id="fresh", amount=3, now=now)
        account.top_up(payment_id="settled", amount=8, now=now)
        await accounts.save(account)
        await uow.commit()
