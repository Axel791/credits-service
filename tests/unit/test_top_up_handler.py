from datetime import UTC, datetime

import pytest

from credits_service.modules.billing.application.commands import TopUp
from credits_service.modules.billing.application.top_up import TopUpHandler
from credits_service.modules.billing.domain.errors import PaymentIdConflict
from credits_service.modules.billing.domain.models import OperationKind
from tests.fakes import (
    FakeUnitOfWork,
    FixedClock,
    InMemoryAccountRepository,
    InMemoryLedgerRepository,
)


class TopUpScenario:
    def __init__(self) -> None:
        self.ledger = InMemoryLedgerRepository()
        self.accounts = InMemoryAccountRepository(self.ledger)
        self.uow = FakeUnitOfWork()
        self.clock = FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
        self.handler = TopUpHandler(
            accounts=self.accounts, ledger=self.ledger, uow=self.uow, clock=self.clock
        )
        self.command = TopUp(user_id=17, payment_id="initial", amount=73)


async def test_new_payment_commits_ledger_entry() -> None:
    scenario = TopUpScenario()
    result = await scenario.handler(scenario.command)
    assert result.replayed is False
    assert result.entry.kind is OperationKind.TOPUP
    assert result.entry.amount == result.entry.balance_after == 73
    assert result.entry.reference == "initial"
    assert result.entry.created_at == scenario.clock.now()
    assert scenario.accounts.balances == {17: 73}
    assert (scenario.uow.commits, scenario.uow.rollbacks) == (1, 0)


@pytest.mark.parametrize("missed_lookups", [0, 1])
async def test_replay_returns_original_entry_without_writing(missed_lookups: int) -> None:
    scenario = TopUpScenario()
    first = await scenario.handler(scenario.command)
    await scenario.handler(TopUp(user_id=17, payment_id="next", amount=21))
    scenario.ledger.missed_lookups = missed_lookups
    replay = await scenario.handler(scenario.command)
    assert replay.replayed is True
    assert replay.entry.model_dump() == first.entry.model_dump()
    assert replay.entry.balance_after == 73
    assert scenario.accounts.balances == {17: 94}
    assert len(scenario.ledger.entries) == 2
    assert (scenario.uow.commits, scenario.uow.rollbacks) == (2, 1 + missed_lookups)


@pytest.mark.parametrize(("user_id", "amount"), [(18, 73), (17, 74)])
@pytest.mark.parametrize("missed_lookups", [0, 1])
async def test_different_payment_data_conflicts(
    user_id: int, amount: int, missed_lookups: int
) -> None:
    scenario = TopUpScenario()
    await scenario.handler(scenario.command)
    scenario.ledger.missed_lookups = missed_lookups
    with pytest.raises(PaymentIdConflict, match="initial") as error:
        await scenario.handler(TopUp(user_id=user_id, payment_id="initial", amount=amount))
    assert error.value.payment_id == "initial"
    assert scenario.accounts.balances == {17: 73}
    assert len(scenario.ledger.entries) == 1
    assert (scenario.uow.commits, scenario.uow.rollbacks) == (1, 1 + missed_lookups)


async def test_second_unique_violation_raises_payment_conflict() -> None:
    scenario = TopUpScenario()
    await scenario.handler(scenario.command)
    scenario.ledger.missed_lookups = 2
    with pytest.raises(PaymentIdConflict, match="initial"):
        await scenario.handler(scenario.command)
    assert len(scenario.ledger.entries) == 1
    assert scenario.accounts.balances == {17: 73}
    assert (scenario.uow.commits, scenario.uow.rollbacks) == (1, 2)
