# ruff: noqa: N818 -- Domain exception names are part of the specified contract.
from typing import TYPE_CHECKING

from credits_service.shared_kernel.domain.errors import DomainError

if TYPE_CHECKING:
    from credits_service.modules.billing.domain.models import OperationKind


class InsufficientCredits(DomainError):
    code = "INSUFFICIENT_CREDITS"

    def __init__(self, *, balance: int, required: int) -> None:
        self.balance = balance
        self.required = required
        super().__init__(f"Balance {balance}, required {required}")


class InvalidAmount(DomainError):
    code = "INVALID_AMOUNT"

    def __init__(self, *, amount: int) -> None:
        self.amount = amount
        super().__init__(f"Amount must be positive, got {amount}")


class InvalidRefund(DomainError):
    code = "INVALID_REFUND"

    def __init__(self, *, entry_id: int) -> None:
        self.entry_id = entry_id
        super().__init__(f"Ledger entry {entry_id} cannot be refunded")


class PaymentIdConflict(DomainError):
    code = "PAYMENT_ID_CONFLICT"

    def __init__(self, *, payment_id: str) -> None:
        self.payment_id = payment_id
        super().__init__(f"payment_id '{payment_id}' was already used with different data")


class DuplicateLedgerEntry(DomainError):
    code = "DUPLICATE_LEDGER_ENTRY"

    def __init__(self, *, kind: "OperationKind", reference: str) -> None:
        self.kind = kind
        self.reference = reference
        super().__init__(f"Ledger entry {kind}:{reference} already exists")
