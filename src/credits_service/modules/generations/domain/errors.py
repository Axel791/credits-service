# ruff: noqa: N818 -- Domain exception names are part of the specified contract.
from typing import TYPE_CHECKING
from uuid import UUID

from credits_service.shared_kernel.domain.errors import DomainError

if TYPE_CHECKING:
    from credits_service.modules.generations.domain.models import GenerationStatus


class GenerationNotFound(DomainError):
    code = "GENERATION_NOT_FOUND"

    def __init__(self, *, generation_id: UUID) -> None:
        self.generation_id = generation_id
        super().__init__(f"Generation {generation_id} not found")


class GenerationResultConflict(DomainError):
    code = "GENERATION_ALREADY_COMPLETED"

    def __init__(
        self, *, generation_id: UUID, current: "GenerationStatus", requested: "GenerationStatus"
    ) -> None:
        self.generation_id = generation_id
        self.current = current
        self.requested = requested
        super().__init__(f"Generation {generation_id} is already {current}, cannot set {requested}")
