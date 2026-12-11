from datetime import UTC, datetime
from uuid import uuid4

import pytest

from credits_service.modules.generations.application.commands import (
    CompleteGeneration,
    CreateGeneration,
)
from credits_service.modules.generations.application.complete_generation import (
    CompleteGenerationHandler,
)
from credits_service.modules.generations.application.create_generation import (
    CreateGenerationHandler,
)
from credits_service.modules.generations.application.errors import InsufficientCredits
from credits_service.modules.generations.domain.errors import GenerationNotFound
from credits_service.modules.generations.domain.models import GenerationStatus
from tests.fakes import FakeCreditsPort, FakeUnitOfWork, FixedClock, InMemoryGenerationRepository


class GenerationScenario:
    def __init__(self, *, balance: int) -> None:
        self.uow = FakeUnitOfWork()
        self.generations = InMemoryGenerationRepository()
        self.credits = FakeCreditsPort(balance=balance)
        self.clock = FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
        self.create = CreateGenerationHandler(
            uow=self.uow,
            generations=self.generations,
            credits=self.credits,
            clock=self.clock,
            cost=12,
        )
        self.complete = CompleteGenerationHandler(
            uow=self.uow, generations=self.generations, credits=self.credits, clock=self.clock
        )
        self.command = CreateGeneration(user_id=17, prompt="a cat")


async def test_create_charges_configured_cost_and_commits() -> None:
    scenario = GenerationScenario(balance=27)
    created = await scenario.create(scenario.command)
    assert created.user_id == 17
    assert created.cost == 12
    assert created.prompt == "a cat"
    assert created.created_at == scenario.clock.now()
    assert created.status is GenerationStatus.PENDING
    assert scenario.credits.charges == [(17, 12, created.id)]
    assert scenario.generations.generations[created.id].model_dump() == created.model_dump()
    assert (scenario.uow.commits, scenario.uow.rollbacks) == (1, 0)


async def test_insufficient_credits_rolls_back_without_creating_generation() -> None:
    scenario = GenerationScenario(balance=6)
    with pytest.raises(InsufficientCredits, match="Balance 6, required 12") as caught:
        await scenario.create(scenario.command)
    assert (caught.value.balance, caught.value.required) == (6, 12)
    assert not scenario.generations.generations
    assert (scenario.uow.commits, scenario.uow.rollbacks) == (0, 1)


@pytest.mark.parametrize(
    ("ok", "expected"), [(False, GenerationStatus.FAILED), (True, GenerationStatus.DONE)]
)
async def test_complete_saves_once_and_refunds_only_failures(
    ok: bool, expected: GenerationStatus
) -> None:
    scenario = GenerationScenario(balance=27)
    created = await scenario.create(scenario.command)
    command = CompleteGeneration(generation_id=created.id, ok=ok)

    first = await scenario.complete(command)
    assert not first.replayed
    assert first.generation.status is expected
    assert scenario.generations.generations[created.id].status is expected
    assert first.generation.completed_at == scenario.clock.now()

    replay = await scenario.complete(command)
    assert replay.replayed
    assert replay.generation.model_dump() == first.generation.model_dump()
    assert scenario.credits.refunds == ([] if ok else [(17, created.id)])
    assert scenario.credits.settlements == ([(17, created.id)] if ok else [])
    assert scenario.generations.saves == 1
    assert (scenario.uow.commits, scenario.uow.rollbacks) == (2, 1)


async def test_unknown_generation_rolls_back_without_touching_billing() -> None:
    scenario = GenerationScenario(balance=27)
    generation_id = uuid4()
    with pytest.raises(GenerationNotFound, match=str(generation_id)):
        await scenario.complete(CompleteGeneration(generation_id=generation_id, ok=False))
    assert not scenario.credits.charges
    assert not scenario.credits.refunds
    assert not scenario.generations.saves
    assert (scenario.uow.commits, scenario.uow.rollbacks) == (0, 1)
