from datetime import UTC, datetime

from credits_service.modules.billing.application.facade import (
    BillingFacadeImpl,
    ChargeResult,
    ChargeStatus,
    RefundResult,
    RefundStatus,
)
from tests.fakes import FixedClock, InMemoryAccountRepository


class BillingScenario:
    def __init__(self) -> None:
        self.accounts = InMemoryAccountRepository()
        self.facade = BillingFacadeImpl(
            accounts=self.accounts, clock=FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
        )


async def test_charge_without_account_does_not_create_one() -> None:
    scenario = BillingScenario()
    result = await scenario.facade.charge(user_id=1, amount=10, reference="g1")
    assert result == ChargeResult(status=ChargeStatus.INSUFFICIENT, balance=0)
    assert not scenario.accounts.balances
    assert not scenario.accounts.entries


async def test_insufficient_credits_do_not_change_account_or_ledger() -> None:
    scenario = BillingScenario()
    scenario.accounts.balances[1] = 3
    result = await scenario.facade.charge(user_id=1, amount=5, reference="g1")
    assert result == ChargeResult(status=ChargeStatus.INSUFFICIENT, balance=3)
    assert scenario.accounts.balances == {1: 3}
    assert not scenario.accounts.entries


async def test_charge_applies_once_and_reports_current_balance_on_replay() -> None:
    scenario = BillingScenario()
    scenario.accounts.balances[1] = 31
    result = await scenario.facade.charge(user_id=1, amount=13, reference="g1")
    assert result == ChargeResult(status=ChargeStatus.CHARGED, balance=18)
    await scenario.facade.charge(user_id=1, amount=1, reference="g2")
    repeated = await scenario.facade.charge(user_id=1, amount=13, reference="g1")
    assert repeated == ChargeResult(status=ChargeStatus.ALREADY_CHARGED, balance=17)
    assert scenario.accounts.balances == {1: 17}
    assert len(scenario.accounts.entries) == 2


async def test_refund_requires_charge_for_same_user() -> None:
    scenario = BillingScenario()
    scenario.accounts.balances.update({1: 31, 2: 10})
    await scenario.facade.charge(user_id=1, amount=13, reference="g1")
    for user_id, reference in [(2, "g1"), (1, "unknown")]:
        result = await scenario.facade.refund(user_id=user_id, reference=reference)
        assert result == RefundResult(status=RefundStatus.NOTHING_TO_REFUND, amount=0)
    assert scenario.accounts.balances == {1: 18, 2: 10}
    assert len(scenario.accounts.entries) == 1


async def test_refund_returns_original_amount_exactly_once() -> None:
    scenario = BillingScenario()
    scenario.accounts.balances[1] = 31
    await scenario.facade.charge(user_id=1, amount=13, reference="g1")
    refund = await scenario.facade.refund(user_id=1, reference="g1")
    replay = await scenario.facade.refund(user_id=1, reference="g1")
    assert refund == RefundResult(status=RefundStatus.REFUNDED, amount=13)
    assert replay == RefundResult(status=RefundStatus.ALREADY_REFUNDED, amount=0)
    assert scenario.accounts.balances == {1: 31}
    assert len(scenario.accounts.entries) == 2


async def test_existing_reference_with_different_user_or_amount_conflicts() -> None:
    scenario = BillingScenario()
    scenario.accounts.balances.update({1: 31, 2: 17})
    await scenario.facade.charge(user_id=1, amount=13, reference="g1")
    for user_id, amount in [(1, 14), (2, 13)]:
        result = await scenario.facade.charge(user_id=user_id, amount=amount, reference="g1")
        assert result.status is ChargeStatus.REFERENCE_CONFLICT
    assert scenario.accounts.balances == {1: 18, 2: 17}
    assert len(scenario.accounts.entries) == 1
