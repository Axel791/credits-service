from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from credits_service.modules.billing.domain.errors import (
    AccountLedgerMismatch,
    DuplicateLedgerEntry,
)
from credits_service.modules.billing.domain.models import (
    Account,
    LedgerEntry,
    OperationKind,
    validate_refund_capacity,
)
from credits_service.modules.billing.infrastructure.tables import (
    AccountRow,
    LedgerEntryRow,
    RefundReservationRow,
)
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
        opening_balance, drafts = account.changes_for_save()
        match = (AccountRow.user_id == account.user_id, AccountRow.balance == opening_balance)
        if not drafts:
            if await self._session.scalar(select(AccountRow.user_id).where(*match)) is None:
                raise AccountLedgerMismatch(user_id=account.user_id)
            return []

        credit_drafts = [draft for draft in drafts if draft.amount > 0]
        if credit_drafts:
            # A detached aggregate may be saved in a later transaction. Lock first, then
            # read reservations under a fresh READ COMMITTED snapshot before writing anything.
            locked = await self._session.scalar(
                select(AccountRow.user_id).where(*match).with_for_update()
            )
            if locked is None:
                raise AccountLedgerMismatch(user_id=account.user_id)
            reserved = await SqlAlchemyLedgerRepository(self._session).reserved_refunds(
                account.user_id
            )
            for draft in credit_drafts:
                validate_refund_capacity(
                    balance=draft.balance_after - draft.amount,
                    amount=draft.amount,
                    reserved_refunds=reserved,
                )

        stmt = (
            update(AccountRow)
            .where(*match)
            .values(balance=account.balance, updated_at=func.now())
            .execution_options(synchronize_session=False)
            .returning(AccountRow.user_id)
        )
        if await self._session.scalar(stmt) is None:
            raise AccountLedgerMismatch(user_id=account.user_id)
        entries: list[LedgerEntry] = []
        for draft in drafts:
            # A separate RETURNING associates each generated id with its draft in order.
            insert_entry = (
                insert(LedgerEntryRow).values(**draft.model_dump()).returning(LedgerEntryRow.id)
            )
            try:
                entry_id = (await self._session.execute(insert_entry)).scalar_one()
            except IntegrityError as exc:
                if constraint_name_of(exc) == LEDGER_UNIQUE_CONSTRAINT:
                    raise DuplicateLedgerEntry(kind=draft.kind, reference=draft.reference) from exc
                raise
            entries.append(LedgerEntry(id=entry_id, **draft.model_dump()))
        account.acknowledge_saved(drafts)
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

    async def reserved_refunds(self, user_id: int) -> int:
        stmt = (
            select(func.sum(LedgerEntryRow.amount))
            .select_from(RefundReservationRow)
            .join(LedgerEntryRow, LedgerEntryRow.id == RefundReservationRow.charge_id)
            .where(RefundReservationRow.user_id == user_id)
        )
        # PostgreSQL sums BIGINT as NUMERIC; negate the exact aggregate in Python.
        return -int(await self._session.scalar(stmt) or 0)

    async def reserve_refund(self, charge: LedgerEntry) -> None:
        await self._session.execute(
            insert(RefundReservationRow).values(charge_id=charge.id, user_id=charge.user_id)
        )

    async def release_refund(self, charge: LedgerEntry) -> bool:
        stmt = (
            delete(RefundReservationRow)
            .where(
                RefundReservationRow.charge_id == charge.id,
                RefundReservationRow.user_id == charge.user_id,
            )
            .returning(RefundReservationRow.charge_id)
        )
        return await self._session.scalar(stmt) is not None
