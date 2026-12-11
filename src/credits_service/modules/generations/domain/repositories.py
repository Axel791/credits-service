from typing import Protocol
from uuid import UUID

from credits_service.modules.generations.domain.models import Generation


class GenerationRepository(Protocol):
    async def add(self, generation: Generation) -> None: ...
    async def get_for_update(self, generation_id: UUID) -> Generation | None: ...
    async def save(self, generation: Generation) -> None: ...
