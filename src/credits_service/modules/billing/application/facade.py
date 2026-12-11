from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from credits_service.modules.billing.domain.errors import InsufficientCredits
from credits_service.modules.billing.domain.models import OperationKind
from credits_service.modules.billing.domain.repositories import AccountRepository, LedgerRepository
from credits_service.shared_kernel.application.clock import Clock


class ChargeStatus(StrEnum):
    CHARGED = "charged"
    INSUFFICIENT = "insufficient"
    ALREADY_CHARGED = "already_charged"


@dataclass(frozen=True, slots=True, kw_only=True)
class ChargeResult:
    status: ChargeStatus
    balance: int  # balance after the call


class RefundStatus(StrEnum):
    REFUNDED = "refunded"
    ALREADY_REFUNDED = "already_refunded"
    NOTHING_TO_REFUND = "nothing_to_refund"


@dataclass(frozen=True, slots=True, kw_only=True)
class RefundResult:
    status: RefundStatus
    amount: int  # credits returned by this call, 0 if none


class BillingFacade(Protocol):
    async def charge(self, *, user_id: int, amount: int, reference: str) -> ChargeResult: ...
    async def refund(self, *, user_id: int, reference: str) -> RefundResult: ...


class BillingFacadeImpl:
    def __init__(
        self, *, accounts: AccountRepository, ledger: LedgerRepository, clock: Clock
    ) -> None:
        self._accounts = accounts
        self._ledger = ledger
        self._clock = clock

    async def charge(self, *, user_id: int, amount: int, reference: str) -> ChargeResult:
        account = await self._accounts.get_for_update(user_id)
        if account is None:
            return ChargeResult(status=ChargeStatus.INSUFFICIENT, balance=0)
        if await self._ledger.find(OperationKind.CHARGE, reference) is not None:
            return ChargeResult(status=ChargeStatus.ALREADY_CHARGED, balance=account.balance)

        try:
            account.charge(amount=amount, reference=reference, now=self._clock.now())
        except InsufficientCredits:
            return ChargeResult(status=ChargeStatus.INSUFFICIENT, balance=account.balance)
        await self._accounts.save(account)
        return ChargeResult(status=ChargeStatus.CHARGED, balance=account.balance)

    async def refund(self, *, user_id: int, reference: str) -> RefundResult:
        charge = await self._ledger.find(OperationKind.CHARGE, reference)
        if charge is None or charge.user_id != user_id:
            return RefundResult(status=RefundStatus.NOTHING_TO_REFUND, amount=0)
        account = await self._accounts.get_for_update(user_id)
        if account is None:
            return RefundResult(status=RefundStatus.NOTHING_TO_REFUND, amount=0)
        if await self._ledger.find(OperationKind.REFUND, reference) is not None:
            return RefundResult(status=RefundStatus.ALREADY_REFUNDED, amount=0)

        refund = account.refund(charge=charge, now=self._clock.now())
        await self._accounts.save(account)
        return RefundResult(status=RefundStatus.REFUNDED, amount=refund.amount)
