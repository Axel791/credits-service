from collections.abc import Hashable
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid4

from pydantic import AwareDatetime, StringConstraints

from credits_service.modules.generations.domain.errors import GenerationResultConflict
from credits_service.shared_kernel.domain.base import AggregateRoot
from credits_service.shared_kernel.domain.types import PositiveCredits, UserId


class GenerationStatus(StrEnum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


class CompletionOutcome(StrEnum):
    DONE = "done"
    FAILED = "failed"
    ALREADY_APPLIED = "already_applied"


Prompt = Annotated[str, StringConstraints(max_length=4000, pattern=r"^[^\x00]*$")]


class Generation(AggregateRoot):
    id: UUID
    user_id: UserId
    status: GenerationStatus
    cost: PositiveCredits
    prompt: Prompt | None
    created_at: AwareDatetime
    completed_at: AwareDatetime | None = None

    @property
    def identity(self) -> Hashable:
        return self.id

    @classmethod
    def create(cls, *, user_id: int, cost: int, prompt: str | None, now: datetime) -> Self:
        return cls(
            id=uuid4(),
            user_id=user_id,
            status=GenerationStatus.PENDING,
            cost=cost,
            prompt=prompt,
            created_at=now,
        )

    def complete(self, *, ok: bool, now: datetime) -> CompletionOutcome:
        target = GenerationStatus.DONE if ok else GenerationStatus.FAILED
        if self.status is GenerationStatus.PENDING:
            # completed_at first: if `now` is naive, validation fails before status changes
            self.completed_at = now
            self.status = target
            return CompletionOutcome.DONE if ok else CompletionOutcome.FAILED
        if self.status is target:
            return CompletionOutcome.ALREADY_APPLIED
        raise GenerationResultConflict(generation_id=self.id, current=self.status, requested=target)
