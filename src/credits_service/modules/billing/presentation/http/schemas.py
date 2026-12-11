from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints

from credits_service.modules.billing.application.queries import BalanceView, OperationView
from credits_service.modules.billing.domain.models import LedgerEntry
from credits_service.shared_kernel.presentation.http.schemas import ApiUserId, StrictBody

CreditAmount = Annotated[int, Field(gt=0, le=1_000_000)]
PaymentId = Annotated[
    str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
]


class TopUpIn(StrictBody):
    user_id: ApiUserId
    payment_id: PaymentId
    amount: CreditAmount


class TopUpOut(BaseModel):
    operation_id: int
    user_id: int
    amount: int
    balance_after: int

    @classmethod
    def from_entry(cls, entry: LedgerEntry) -> Self:
        return cls(
            operation_id=entry.id,
            user_id=entry.user_id,
            amount=entry.amount,
            balance_after=entry.balance_after,
        )


class OperationOut(BaseModel):
    id: int
    kind: str
    amount: int
    balance_after: int
    reference: str
    created_at: datetime

    @classmethod
    def from_view(cls, view: OperationView) -> Self:
        return cls.model_validate(view, from_attributes=True)


class BalanceOut(BaseModel):
    user_id: int
    balance: int
    operations: list[OperationOut]
    next_cursor: int | None

    @classmethod
    def from_view(cls, view: BalanceView) -> Self:
        return cls(
            user_id=view.user_id,
            balance=view.balance,
            operations=[OperationOut.from_view(item) for item in view.operations],
            next_cursor=view.next_cursor,
        )
