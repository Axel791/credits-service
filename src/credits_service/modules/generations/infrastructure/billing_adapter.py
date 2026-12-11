from uuid import UUID

from credits_service.modules.billing.contracts import BillingFacade, ChargeStatus, RefundStatus
from credits_service.modules.generations.application.errors import CreditsInvariantViolation
from credits_service.modules.generations.application.ports import ChargeOutcome


class BillingAdapter:
    def __init__(self, billing: BillingFacade) -> None:
        self._billing = billing

    async def charge(self, *, user_id: int, amount: int, generation_id: UUID) -> ChargeOutcome:
        result = await self._billing.charge(
            user_id=user_id, amount=amount, reference=str(generation_id)
        )
        match result.status:
            case ChargeStatus.CHARGED:
                return ChargeOutcome(charged=True, balance=result.balance)
            case ChargeStatus.INSUFFICIENT:
                return ChargeOutcome(charged=False, balance=result.balance)
            case ChargeStatus.ALREADY_CHARGED:
                # a fresh generation id can never be charged twice
                raise CreditsInvariantViolation(
                    detail=f"Generation {generation_id} already charged"
                )

            case ChargeStatus.REFERENCE_CONFLICT:
                raise CreditsInvariantViolation(
                    detail=f"Generation {generation_id} conflicts with another charge"
                )

    async def refund(self, *, user_id: int, generation_id: UUID) -> None:
        result = await self._billing.refund(user_id=user_id, reference=str(generation_id))
        if result.status is RefundStatus.NOTHING_TO_REFUND:
            raise CreditsInvariantViolation(
                detail=f"No refundable charge for generation {generation_id}"
            )

    async def settle(self, *, user_id: int, generation_id: UUID) -> None:
        if not await self._billing.settle(user_id=user_id, reference=str(generation_id)):
            raise CreditsInvariantViolation(
                detail=f"No reserved charge to settle for generation {generation_id}"
            )
