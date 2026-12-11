from datetime import datetime
from types import TracebackType
from typing import Self
from uuid import UUID

from credits_service.modules.billing.contracts import (
    ChargeResult,
    ChargeStatus,
    RefundResult,
    RefundStatus,
)
from credits_service.modules.billing.domain.errors import DuplicateLedgerEntry
from credits_service.modules.billing.domain.models import Account, LedgerEntry, OperationKind
from credits_service.modules.generations.application.ports import ChargeOutcome
from credits_service.modules.generations.domain.models import Generation


class FixedClock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def now(self) -> datetime:
        return self.at


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0
        self._committed = False

    async def __aenter__(self) -> Self:
        self._committed = False
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if exc_type is not None or not self._committed:
            await self.rollback()

    async def commit(self) -> None:
        self.commits += 1
        self._committed = True

    async def rollback(self) -> None:
        self.rollbacks += 1


class InMemoryAccountRepository:
    """Implements the AccountRepository port in memory, as a REST or gRPC adapter could."""

    def __init__(self) -> None:
        self.balances: dict[int, int] = {}
        self.entries: dict[tuple[OperationKind, str], LedgerEntry] = {}
        # Hide committed winners during selected lookups to simulate a concurrent insert.
        self.missed_lookups = 0

    async def get_for_update(self, user_id: int) -> Account | None:
        if user_id not in self.balances:
            return None
        return Account(user_id=user_id, balance=self.balances[user_id])

    async def get_or_create_for_update(self, user_id: int) -> Account:
        return Account(user_id=user_id, balance=self.balances.get(user_id, 0))

    async def find_entry(self, kind: OperationKind, reference: str) -> LedgerEntry | None:
        if self.missed_lookups > 0:
            self.missed_lookups -= 1
            return None
        return self.entries.get((kind, reference))

    async def save(self, account: Account) -> list[LedgerEntry]:
        drafts = account.pull_pending_entries()
        # Like the database: one duplicate rejects the whole save.
        duplicate = next((d for d in drafts if (d.kind, d.reference) in self.entries), None)
        if duplicate is not None:
            raise DuplicateLedgerEntry(kind=duplicate.kind, reference=duplicate.reference)
        saved = []
        for draft in drafts:
            entry = LedgerEntry(id=len(self.entries) + 1, **draft.model_dump())
            self.entries[draft.kind, draft.reference] = entry
            saved.append(entry)
        if drafts:
            self.balances[account.user_id] = account.balance
        return saved


class InMemoryGenerationRepository:
    def __init__(self) -> None:
        self.generations: dict[UUID, Generation] = {}
        self.saves = 0

    async def add(self, generation: Generation) -> None:
        self.generations[generation.id] = generation.model_copy(deep=True)

    async def get_for_update(self, generation_id: UUID) -> Generation | None:
        generation = self.generations.get(generation_id)
        return generation.model_copy(deep=True) if generation is not None else None

    async def save(self, generation: Generation) -> None:
        self.generations[generation.id] = generation.model_copy(deep=True)
        self.saves += 1


class FakeCreditsPort:
    def __init__(self, *, balance: int) -> None:
        self.balance = balance
        self.charges: list[tuple[int, int, UUID]] = []
        self.refunds: list[tuple[int, UUID]] = []

    async def charge(self, *, user_id: int, amount: int, generation_id: UUID) -> ChargeOutcome:
        self.charges.append((user_id, amount, generation_id))
        if self.balance < amount:
            return ChargeOutcome(charged=False, balance=self.balance)
        self.balance -= amount
        return ChargeOutcome(charged=True, balance=self.balance)

    async def refund(self, *, user_id: int, generation_id: UUID) -> None:
        self.refunds.append((user_id, generation_id))


class FakeBillingFacade:
    def __init__(self) -> None:
        self.charge_result = ChargeResult(status=ChargeStatus.CHARGED, balance=0)
        self.refund_result = RefundResult(status=RefundStatus.REFUNDED, amount=0)
        self.charges: list[tuple[int, int, str]] = []
        self.refunds: list[tuple[int, str]] = []

    async def charge(self, *, user_id: int, amount: int, reference: str) -> ChargeResult:
        self.charges.append((user_id, amount, reference))
        return self.charge_result

    async def refund(self, *, user_id: int, reference: str) -> RefundResult:
        self.refunds.append((user_id, reference))
        return self.refund_result
