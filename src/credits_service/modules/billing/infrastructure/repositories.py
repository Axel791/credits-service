from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from credits_service.modules.billing.domain.errors import DuplicateLedgerEntry
from credits_service.modules.billing.domain.models import Account, LedgerEntry, OperationKind
from credits_service.modules.billing.infrastructure.tables import AccountRow, LedgerEntryRow
from credits_service.shared_kernel.infrastructure.db_errors import constraint_name_of

LEDGER_UNIQUE_CONSTRAINT = "uq_ledger_entries_kind_reference"


class SqlAlchemyAccountRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_for_update(self, user_id: int) -> Account | None:
        stmt = (
            select(AccountRow.user_id, AccountRow.balance)
            .where(AccountRow.user_id == user_id)
            .with_for_update()
        )
        row = (await self._session.execute(stmt)).one_or_none()
        return None if row is None else Account(user_id=row.user_id, balance=row.balance)

    async def get_or_create_for_update(self, user_id: int) -> Account:
        await self._session.execute(
            pg_insert(AccountRow)
            .values(user_id=user_id)
            .on_conflict_do_nothing(index_elements=[AccountRow.user_id])
        )
        account = await self.get_for_update(user_id)
        if account is None:
            raise RuntimeError(f"Account {user_id} disappeared after upsert")
        return account

    async def save(self, account: Account) -> list[LedgerEntry]:
        await self._session.execute(
            update(AccountRow)
            .where(AccountRow.user_id == account.user_id)
            .values(balance=account.balance, updated_at=func.now())
            .execution_options(synchronize_session=False)
        )
        entries: list[LedgerEntry] = []
        for draft in account.pull_pending_entries():
            # A separate RETURNING associates each generated id with its draft in order.
            stmt = insert(LedgerEntryRow).values(**draft.model_dump()).returning(LedgerEntryRow.id)
            try:
                entry_id = (await self._session.execute(stmt)).scalar_one()
            except IntegrityError as exc:
                if constraint_name_of(exc) == LEDGER_UNIQUE_CONSTRAINT:
                    raise DuplicateLedgerEntry(kind=draft.kind, reference=draft.reference) from exc
                raise
            entries.append(LedgerEntry(id=entry_id, **draft.model_dump()))
        return entries


class SqlAlchemyLedgerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def find(self, kind: OperationKind, reference: str) -> LedgerEntry | None:
        stmt = select(
            LedgerEntryRow.id,
            LedgerEntryRow.user_id,
            LedgerEntryRow.kind,
            LedgerEntryRow.amount,
            LedgerEntryRow.balance_after,
            LedgerEntryRow.reference,
            LedgerEntryRow.created_at,
        ).where(LedgerEntryRow.kind == kind, LedgerEntryRow.reference == reference)
        row = (await self._session.execute(stmt)).mappings().one_or_none()
        return None if row is None else LedgerEntry.model_validate(row)
