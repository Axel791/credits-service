from credits_service.modules.generations.application.commands import CreateGeneration
from credits_service.modules.generations.application.errors import InsufficientCredits
from credits_service.modules.generations.application.ports import CreditsPort
from credits_service.modules.generations.domain.models import Generation
from credits_service.modules.generations.domain.repositories import GenerationRepository
from credits_service.shared_kernel.application.clock import Clock
from credits_service.shared_kernel.application.uow import UnitOfWork


class CreateGenerationHandler:
    def __init__(
        self,
        *,
        uow: UnitOfWork,
        generations: GenerationRepository,
        credits: CreditsPort,
        clock: Clock,
        cost: int,
    ) -> None:
        self._uow = uow
        self._generations = generations
        self._credits = credits
        self._clock = clock
        self._cost = cost

    async def __call__(self, command: CreateGeneration) -> Generation:
        async with self._uow:
            generation = Generation.create(
                user_id=command.user_id,
                cost=self._cost,
                prompt=command.prompt,
                now=self._clock.now(),
            )
            outcome = await self._credits.charge(
                user_id=generation.user_id, amount=generation.cost, generation_id=generation.id
            )
            if not outcome.charged:
                raise InsufficientCredits(balance=outcome.balance, required=generation.cost)
            await self._generations.add(generation)
            await self._uow.commit()
            return generation
