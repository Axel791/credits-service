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
from credits_service.modules.billing.domain.errors import (
    AccountLedgerMismatch,
    DuplicateLedgerEntry,
)
from credits_service.modules.billing.domain.models import (
    Account,
    LedgerEntry,
    LedgerEntryDraft,
    OperationKind,
    validate_refund_capacity,
)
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


class InMemoryLedgerRepository:
    def __init__(self) -> None:
        self.entries: dict[tuple[OperationKind, str], LedgerEntry] = {}
        self._reservations: dict[int, LedgerEntry] = {}
        # Hide committed winners during selected lookups to simulate a concurrent insert.
        self.missed_lookups = 0

    async def find(self, kind: OperationKind, reference: str) -> LedgerEntry | None:
        if self.missed_lookups > 0:
            self.missed_lookups -= 1
            return None
        return self.entries.get((kind, reference))

    async def reserved_refunds(self, user_id: int) -> int:
        return sum(
            -charge.amount for charge in self._reservations.values() if charge.user_id == user_id
        )

    async def reserve_refund(self, charge: LedgerEntry) -> None:
        assert charge.id not in self._reservations
        self._reservations[charge.id] = charge

    async def release_refund(self, charge: LedgerEntry) -> bool:
        if (
            charge.id not in self._reservations
            or self._reservations[charge.id].user_id != charge.user_id
        ):
            return False
        del self._reservations[charge.id]
        return True

    def append(self, draft: LedgerEntryDraft) -> LedgerEntry:
        key = draft.kind, draft.reference
        if key in self.entries:
            raise DuplicateLedgerEntry(kind=draft.kind, reference=draft.reference)
        entry = LedgerEntry(id=len(self.entries) + 1, **draft.model_dump())
        self.entries[key] = entry
        return entry


class InMemoryAccountRepository:
    def __init__(self, ledger: InMemoryLedgerRepository) -> None:
        self.ledger = ledger
        self.balances: dict[int, int] = {}

    async def get_for_update(self, user_id: int) -> Account | None:
        if user_id not in self.balances:
            return None
        return Account(user_id=user_id, balance=self.balances[user_id])

    async def get_or_create_for_update(self, user_id: int) -> Account:
        return Account(user_id=user_id, balance=self.balances.get(user_id, 0))

    async def save(self, account: Account) -> list[LedgerEntry]:
        opening_balance, drafts = account.changes_for_save()
        if opening_balance != self.balances.get(account.user_id, 0):
            raise AccountLedgerMismatch(user_id=account.user_id)
        if not drafts:
            return []
        reserved = await self.ledger.reserved_refunds(account.user_id)
        for draft in drafts:
            if draft.amount > 0:
                validate_refund_capacity(
                    balance=draft.balance_after - draft.amount,
                    amount=draft.amount,
                    reserved_refunds=reserved,
                )
        entries = [self.ledger.append(draft) for draft in drafts]
        account.acknowledge_saved(drafts)
        self.balances[account.user_id] = account.balance
        return entries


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
        self.settlements: list[tuple[int, UUID]] = []

    async def charge(self, *, user_id: int, amount: int, generation_id: UUID) -> ChargeOutcome:
        self.charges.append((user_id, amount, generation_id))
        if self.balance < amount:
            return ChargeOutcome(charged=False, balance=self.balance)
        self.balance -= amount
        return ChargeOutcome(charged=True, balance=self.balance)

    async def refund(self, *, user_id: int, generation_id: UUID) -> None:
        self.refunds.append((user_id, generation_id))

    async def settle(self, *, user_id: int, generation_id: UUID) -> None:
        self.settlements.append((user_id, generation_id))


class FakeBillingFacade:
    def __init__(self) -> None:
        self.charge_result = ChargeResult(status=ChargeStatus.CHARGED, balance=0)
        self.refund_result = RefundResult(status=RefundStatus.REFUNDED, amount=0)
        self.charges: list[tuple[int, int, str]] = []
        self.refunds: list[tuple[int, str]] = []
        self.settlements: list[tuple[int, str]] = []
        self.settled = True

    async def charge(self, *, user_id: int, amount: int, reference: str) -> ChargeResult:
        self.charges.append((user_id, amount, reference))
        return self.charge_result

    async def refund(self, *, user_id: int, reference: str) -> RefundResult:
        self.refunds.append((user_id, reference))
        return self.refund_result

    async def settle(self, *, user_id: int, reference: str) -> bool:
        self.settlements.append((user_id, reference))
        return self.settled
