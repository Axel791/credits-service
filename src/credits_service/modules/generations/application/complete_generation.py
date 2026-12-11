from credits_service.modules.generations.application.commands import (
    CompleteGeneration,
    CompleteGenerationResult,
)
from credits_service.modules.generations.application.ports import CreditsPort
from credits_service.modules.generations.domain.errors import GenerationNotFound
from credits_service.modules.generations.domain.models import CompletionOutcome
from credits_service.modules.generations.domain.repositories import GenerationRepository
from credits_service.shared_kernel.application.clock import Clock
from credits_service.shared_kernel.application.uow import UnitOfWork


class CompleteGenerationHandler:
    def __init__(
        self,
        *,
        uow: UnitOfWork,
        generations: GenerationRepository,
        credits: CreditsPort,
        clock: Clock,
    ) -> None:
        self._uow = uow
        self._generations = generations
        self._credits = credits
        self._clock = clock

    async def __call__(self, command: CompleteGeneration) -> CompleteGenerationResult:
        async with self._uow:
            generation = await self._generations.get_for_update(command.generation_id)
            if generation is None:
                raise GenerationNotFound(generation_id=command.generation_id)
            outcome = generation.complete(ok=command.ok, now=self._clock.now())
            if outcome is CompletionOutcome.ALREADY_APPLIED:
                return CompleteGenerationResult(generation=generation, replayed=True)
            if outcome is CompletionOutcome.FAILED:
                await self._credits.refund(user_id=generation.user_id, generation_id=generation.id)
            else:
                await self._credits.settle(user_id=generation.user_id, generation_id=generation.id)
            await self._generations.save(generation)
            await self._uow.commit()
            return CompleteGenerationResult(generation=generation, replayed=False)
