from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class ChargeOutcome:
    charged: bool
    balance: int


class CreditsPort(Protocol):
    async def charge(self, *, user_id: int, amount: int, generation_id: UUID) -> ChargeOutcome: ...
    async def refund(self, *, user_id: int, generation_id: UUID) -> None: ...
    async def settle(self, *, user_id: int, generation_id: UUID) -> None: ...
