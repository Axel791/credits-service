from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from credits_service.modules.billing.application.queries import (
    BalanceView,
    GetBalance,
    OperationView,
)
from credits_service.modules.billing.domain.models import OperationKind
from credits_service.modules.billing.infrastructure.postgres.tables import (
    AccountRow,
    LedgerEntryRow,
)


class SqlAlchemyBalanceReader:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def read(self, query: GetBalance) -> BalanceView:
        await self._session.connection(
            execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}
        )
        balance = await self._session.scalar(
            select(AccountRow.balance).where(AccountRow.user_id == query.user_id)
        )
        stmt = select(
            LedgerEntryRow.id,
            LedgerEntryRow.kind,
            LedgerEntryRow.amount,
            LedgerEntryRow.balance_after,
            LedgerEntryRow.reference,
            LedgerEntryRow.created_at,
        ).where(LedgerEntryRow.user_id == query.user_id)
        if query.cursor is not None:
            stmt = stmt.where(LedgerEntryRow.id < query.cursor)
        rows = (
            await self._session.execute(
                stmt.order_by(LedgerEntryRow.id.desc()).limit(query.limit + 1)
            )
        ).all()
        operations = tuple(
            OperationView(
                id=row.id,
                kind=OperationKind(row.kind),
                amount=row.amount,
                balance_after=row.balance_after,
                reference=row.reference,
                created_at=row.created_at,
            )
            for row in rows[: query.limit]
        )
        return BalanceView(
            user_id=query.user_id,
            balance=balance or 0,
            operations=operations,
            next_cursor=operations[-1].id if len(rows) > query.limit else None,
        )
