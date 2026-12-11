from collections.abc import Hashable
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    StringConstraints,
    model_validator,
)

from credits_service.modules.billing.domain.errors import (
    AccountLedgerMismatch,
    BalanceLimitExceeded,
    InsufficientCredits,
    InvalidAmount,
    InvalidRefund,
)
from credits_service.shared_kernel.domain.base import AggregateRoot, Entity, ValueObject
from credits_service.shared_kernel.domain.types import MAX_BIGINT, Credits, UserId


class OperationKind(StrEnum):
    TOPUP = "topup"
    CHARGE = "charge"
    REFUND = "refund"


Reference = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class _LedgerFields(BaseModel):
    user_id: UserId
    kind: OperationKind
    amount: Annotated[int, Field(ge=-MAX_BIGINT - 1, le=MAX_BIGINT)]
    balance_after: Credits
    reference: Reference
    created_at: AwareDatetime

    @model_validator(mode="after")
    def validate_amount_sign(self) -> Self:
        if self.amount == 0 or (self.kind is OperationKind.CHARGE) != (self.amount < 0):
            raise ValueError("Amount sign does not match the operation kind")
        return self


class LedgerEntryDraft(_LedgerFields, ValueObject):
    pass


class LedgerEntry(_LedgerFields, Entity):
    model_config = ConfigDict(frozen=True)

    id: Annotated[int, Field(gt=0, le=MAX_BIGINT)]

    @property
    def identity(self) -> Hashable:
        return self.id


def validate_refund_capacity(*, balance: int, amount: int, reserved_refunds: int) -> None:
    if reserved_refunds < 0:
        raise ValueError("Reserved refunds cannot be negative")
    if balance + amount + reserved_refunds > MAX_BIGINT:
        raise BalanceLimitExceeded(
            balance=balance, amount=amount, reserved_refunds=reserved_refunds
        )


class Account(AggregateRoot):
    user_id: Annotated[UserId, Field(frozen=True)]
    balance: Annotated[Credits, Field(frozen=True)]
    _pending: list[LedgerEntryDraft] = PrivateAttr(default_factory=list)
    _has_unacknowledged_drain: bool = PrivateAttr(default=False)

    @property
    def identity(self) -> Hashable:
        return self.user_id

    def top_up(self, *, payment_id: str, amount: int, now: datetime) -> LedgerEntryDraft:
        if amount <= 0:
            raise InvalidAmount(amount=amount)
        return self._record(kind=OperationKind.TOPUP, amount=amount, reference=payment_id, now=now)

    def charge(self, *, amount: int, reference: str, now: datetime) -> LedgerEntryDraft:
        if amount <= 0:
            raise InvalidAmount(amount=amount)
        if amount > self.balance:
            raise InsufficientCredits(balance=self.balance, required=amount)
        return self._record(kind=OperationKind.CHARGE, amount=-amount, reference=reference, now=now)

    def refund(self, *, charge: LedgerEntry, now: datetime) -> LedgerEntryDraft:
        if charge.kind is not OperationKind.CHARGE or charge.user_id != self.user_id:
            raise InvalidRefund(entry_id=charge.id)
        return self._record(
            kind=OperationKind.REFUND, amount=-charge.amount, reference=charge.reference, now=now
        )

    def changes_for_save(self) -> tuple[int, tuple[LedgerEntryDraft, ...]]:
        """Return the balance the stored account must still have and its ordered changes."""
        if self._has_unacknowledged_drain:
            raise AccountLedgerMismatch(user_id=self.user_id)
        opening_balance = self.balance
        for entry in reversed(self._pending):
            if entry.user_id != self.user_id or entry.balance_after != opening_balance:
                raise AccountLedgerMismatch(user_id=self.user_id)
            opening_balance -= entry.amount
        return opening_balance, tuple(self._pending)

    def acknowledge_saved(self, drafts: tuple[LedgerEntryDraft, ...]) -> None:
        if self._has_unacknowledged_drain or tuple(self._pending[: len(drafts)]) != drafts:
            raise AccountLedgerMismatch(user_id=self.user_id)
        del self._pending[: len(drafts)]

    def pull_pending_entries(self) -> list[LedgerEntryDraft]:
        entries, self._pending = self._pending, []
        if entries:
            # A caller that drained the events cannot later persist this aggregate independently.
            self._has_unacknowledged_drain = True
        return entries

    def _record(
        self,
        *,
        kind: OperationKind,
        amount: int,
        reference: str,
        now: datetime,
    ) -> LedgerEntryDraft:
        balance_after = self.balance + amount
        validate_refund_capacity(balance=self.balance, amount=amount, reserved_refunds=0)
        draft = LedgerEntryDraft(
            user_id=self.user_id,
            kind=kind,
            amount=amount,
            balance_after=balance_after,
            reference=reference,
            created_at=now,
        )
        # The validated draft is the only source of account balance changes.
        object.__setattr__(self, "balance", draft.balance_after)
        self._pending.append(draft)
        return draft
