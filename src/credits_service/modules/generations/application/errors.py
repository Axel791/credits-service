# ruff: noqa: N818 -- Domain exception names are part of the specified contract.
from credits_service.shared_kernel.domain.errors import DomainError


class InsufficientCredits(DomainError):
    code = "INSUFFICIENT_CREDITS"

    def __init__(self, *, balance: int, required: int) -> None:
        self.balance = balance
        self.required = required
        super().__init__(f"Balance {balance}, required {required}")


class CreditsInvariantViolation(DomainError):
    code = "CREDITS_INVARIANT_VIOLATION"

    def __init__(self, *, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)
