from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from credits_service.modules.billing.domain.models import OperationKind
from credits_service.shared_kernel.application.uow import UnitOfWork


@dataclass(frozen=True, slots=True, kw_only=True)
class GetBalance:
    user_id: int
    limit: int
    cursor: int | None


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationView:
    id: int
    kind: OperationKind
    amount: int
    balance_after: int
    reference: str
    created_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class BalanceView:
    user_id: int
    balance: int
    operations: tuple[OperationView, ...]
    next_cursor: int | None


class BalanceReader(Protocol):
    async def read(self, query: GetBalance) -> BalanceView: ...


class GetBalanceHandler:
    def __init__(self, *, uow: UnitOfWork, reader: BalanceReader) -> None:
        self._uow = uow
        self._reader = reader

    async def __call__(self, query: GetBalance) -> BalanceView:
        async with self._uow:
            return await self._reader.read(query)
