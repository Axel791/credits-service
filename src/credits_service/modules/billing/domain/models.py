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
    """An operation recorded by the account and not yet stored."""


class LedgerEntry(_LedgerFields, Entity):
    """A stored, immutable operation of an account."""

    model_config = ConfigDict(frozen=True)

    id: Annotated[int, Field(gt=0, le=MAX_BIGINT)]

    @property
    def identity(self) -> Hashable:
        return self.id

    def repeats(self, *, user_id: int, amount: int) -> bool:
        """A request with this entry's reference repeats it only if user and amount match too."""
        return self.user_id == user_id and self.amount == amount


class Account(AggregateRoot):
    """Balance of one user. Every change goes through a method and leaves a ledger entry."""

    user_id: Annotated[UserId, Field(frozen=True)]
    balance: Annotated[Credits, Field(frozen=True)]
    _pending: list[LedgerEntryDraft] = PrivateAttr(default_factory=list)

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

    def pull_pending_entries(self) -> list[LedgerEntryDraft]:
        """Hand the recorded operations to the repository, oldest first."""
        entries, self._pending = self._pending, []
        return entries

    def _record(
        self,
        *,
        kind: OperationKind,
        amount: int,
        reference: str,
        now: datetime,
    ) -> LedgerEntryDraft:
        # One top-up is at most 1 000 000 credits, so the limit takes ~9e12 requests to reach.
        # The check keeps an impossible overflow a clear business error instead of a DB error.
        if self.balance + amount > MAX_BIGINT:
            raise BalanceLimitExceeded(balance=self.balance, amount=amount)
        draft = LedgerEntryDraft(
            user_id=self.user_id,
            kind=kind,
            amount=amount,
            balance_after=self.balance + amount,
            reference=reference,
            created_at=now,
        )
        # The validated draft is the only source of balance changes.
        object.__setattr__(self, "balance", draft.balance_after)
        self._pending.append(draft)
        return draft
