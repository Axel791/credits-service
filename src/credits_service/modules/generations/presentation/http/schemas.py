from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, StringConstraints

from credits_service.modules.generations.domain.models import Generation
from credits_service.shared_kernel.presentation.http.schemas import ApiUserId, StrictBody

ApiPrompt = Annotated[str, StringConstraints(max_length=4000, pattern=r"^[^\x00]*$")]


class CreateGenerationIn(StrictBody):
    user_id: ApiUserId
    prompt: ApiPrompt | None = None


class CompleteIn(StrictBody):
    ok: bool


class GenerationOut(BaseModel):
    id: UUID
    user_id: int
    status: str
    cost: int
    created_at: datetime
    completed_at: datetime | None

    @classmethod
    def from_generation(cls, generation: Generation) -> Self:
        return cls.model_validate(generation, from_attributes=True)
