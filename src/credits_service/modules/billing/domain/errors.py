# ruff: noqa: N818 -- Domain exception names are part of the specified contract.
from typing import TYPE_CHECKING

from credits_service.shared_kernel.domain.errors import DomainError
from credits_service.shared_kernel.domain.types import MAX_BIGINT

if TYPE_CHECKING:
    from credits_service.modules.billing.domain.models import OperationKind


class InsufficientCredits(DomainError):
    code = "INSUFFICIENT_CREDITS"

    def __init__(self, *, balance: int, required: int) -> None:
        self.balance = balance
        self.required = required
        super().__init__(f"Balance {balance}, required {required}")


class BalanceLimitExceeded(DomainError):
    code = "BALANCE_LIMIT_EXCEEDED"

    def __init__(self, *, balance: int, amount: int, reserved_refunds: int = 0) -> None:
        self.balance = balance
        self.amount = amount
        self.reserved_refunds = reserved_refunds
        super().__init__(
            f"Adding {amount} to balance {balance} with {reserved_refunds} "
            f"reserved for refunds exceeds {MAX_BIGINT}"
        )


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


class AccountLedgerMismatch(DomainError):
    code = "ACCOUNT_LEDGER_MISMATCH"

    def __init__(self, *, user_id: int) -> None:
        self.user_id = user_id
        super().__init__(f"Ledger changes do not match the saved balance for account {user_id}")
