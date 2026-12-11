from dataclasses import dataclass

from credits_service.modules.billing.domain.models import LedgerEntry


@dataclass(frozen=True, slots=True, kw_only=True)
class TopUp:
    user_id: int
    payment_id: str
    amount: int


@dataclass(frozen=True, slots=True, kw_only=True)
class TopUpResult:
    entry: LedgerEntry
    replayed: bool
