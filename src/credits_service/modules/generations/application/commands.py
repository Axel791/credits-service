from dataclasses import dataclass
from uuid import UUID

from credits_service.modules.generations.domain.models import Generation


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateGeneration:
    user_id: int
    prompt: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class CompleteGeneration:
    generation_id: UUID
    ok: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class CompleteGenerationResult:
    generation: Generation
    replayed: bool
