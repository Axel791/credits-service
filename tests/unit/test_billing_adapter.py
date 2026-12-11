from uuid import uuid4

import pytest

from credits_service.modules.billing.contracts import (
    ChargeResult,
    ChargeStatus,
    RefundResult,
    RefundStatus,
)
from credits_service.modules.generations.application.errors import CreditsInvariantViolation
from credits_service.modules.generations.application.ports import ChargeOutcome
from credits_service.modules.generations.infrastructure.billing_adapter import BillingAdapter
from tests.fakes import FakeBillingFacade


@pytest.mark.parametrize(
    ("status", "charged"), [(ChargeStatus.CHARGED, True), (ChargeStatus.INSUFFICIENT, False)]
)
async def test_charge_translates_balance_and_passes_generation_reference(
    status: ChargeStatus, charged: bool
) -> None:
    generation_id = uuid4()
    billing = FakeBillingFacade()
    billing.charge_result = ChargeResult(status=status, balance=27)
    outcome = await BillingAdapter(billing).charge(
        user_id=19, amount=13, generation_id=generation_id
    )
    assert outcome == ChargeOutcome(charged=charged, balance=27)
    assert billing.charges == [(19, 13, str(generation_id))]


@pytest.mark.parametrize("status", [ChargeStatus.ALREADY_CHARGED, ChargeStatus.REFERENCE_CONFLICT])
async def test_unexpected_existing_charge_signals_invariant_violation(status: ChargeStatus) -> None:
    generation_id = uuid4()
    billing = FakeBillingFacade()
    billing.charge_result = ChargeResult(status=status, balance=2)
    with pytest.raises(CreditsInvariantViolation, match=str(generation_id)):
        await BillingAdapter(billing).charge(user_id=19, amount=13, generation_id=generation_id)


@pytest.mark.parametrize("status", [RefundStatus.REFUNDED, RefundStatus.ALREADY_REFUNDED])
async def test_refund_accepts_new_and_previously_completed_refunds(status: RefundStatus) -> None:
    generation_id = uuid4()
    billing = FakeBillingFacade()
    billing.refund_result = RefundResult(
        status=status, amount=13 if status is RefundStatus.REFUNDED else 0
    )
    await BillingAdapter(billing).refund(user_id=19, generation_id=generation_id)
    assert billing.refunds == [(19, str(generation_id))]


async def test_absent_charge_prevents_completion() -> None:
    generation_id = uuid4()
    billing = FakeBillingFacade()
    billing.refund_result = RefundResult(status=RefundStatus.NOTHING_TO_REFUND, amount=0)
    with pytest.raises(CreditsInvariantViolation, match=str(generation_id)):
        await BillingAdapter(billing).refund(user_id=19, generation_id=generation_id)


async def test_settlement_requires_open_charge_for_generation() -> None:
    generation_id = uuid4()
    billing = FakeBillingFacade()
    adapter = BillingAdapter(billing)
    await adapter.settle(user_id=19, generation_id=generation_id)
    assert billing.settlements == [(19, str(generation_id))]
    billing.settled = False
    with pytest.raises(CreditsInvariantViolation, match=str(generation_id)):
        await adapter.settle(user_id=19, generation_id=generation_id)
