from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from pydantic import ValidationError

from credits_service.modules.generations.domain.errors import GenerationResultConflict
from credits_service.modules.generations.domain.models import (
    CompletionOutcome,
    Generation,
    GenerationStatus,
)

CREATED = datetime(2026, 1, 1, tzinfo=UTC)
COMPLETED = CREATED + timedelta(minutes=1)
RETRIED = COMPLETED + timedelta(minutes=5)


def new_generation(prompt: str | None = None) -> Generation:
    return Generation.create(user_id=1, cost=17, prompt=prompt, now=CREATED)


@pytest.mark.parametrize("prompt", [None, "", "я" * 4000, "a\nb"])
def test_create_assigns_unique_id_and_pending_state(prompt: str | None) -> None:
    generation = new_generation(prompt)
    assert isinstance(generation.id, UUID)
    assert generation.id.version == 4
    assert generation.identity == generation.id
    assert new_generation(prompt).id != generation.id
    assert generation.user_id == 1
    assert generation.cost == 17
    assert generation.prompt == prompt
    assert generation.status is GenerationStatus.PENDING
    assert generation.completed_at is None
    assert generation.created_at == CREATED
    assert generation.created_at.utcoffset() == timedelta(0)


@pytest.mark.parametrize("prompt", ["p" * 4001, "a\x00b"])
def test_invalid_prompt_is_rejected(prompt: str) -> None:
    with pytest.raises(ValidationError):
        new_generation(prompt)


@pytest.mark.parametrize(
    ("ok", "outcome", "status"),
    [
        (True, CompletionOutcome.DONE, GenerationStatus.DONE),
        (False, CompletionOutcome.FAILED, GenerationStatus.FAILED),
    ],
)
def test_complete_pending_sets_status_and_completion_time(
    ok: bool, outcome: CompletionOutcome, status: GenerationStatus
) -> None:
    generation = new_generation()
    assert generation.complete(ok=ok, now=COMPLETED) is outcome
    assert generation.status is status
    assert generation.completed_at == COMPLETED
    assert generation.created_at == CREATED


@pytest.mark.parametrize("ok", [True, False])
def test_repeating_the_same_result_preserves_the_first_timestamp(ok: bool) -> None:
    generation = new_generation()
    generation.complete(ok=ok, now=COMPLETED)
    before = generation.model_dump()
    assert generation.complete(ok=ok, now=RETRIED) is CompletionOutcome.ALREADY_APPLIED
    assert generation.model_dump() == before


@pytest.mark.parametrize(
    ("ok", "current", "requested"),
    [
        (True, GenerationStatus.DONE, GenerationStatus.FAILED),
        (False, GenerationStatus.FAILED, GenerationStatus.DONE),
    ],
)
def test_conflicting_result_preserves_terminal_state(
    ok: bool, current: GenerationStatus, requested: GenerationStatus
) -> None:
    generation = new_generation()
    generation.complete(ok=ok, now=COMPLETED)
    before = generation.model_dump()
    with pytest.raises(
        GenerationResultConflict, match=f"is already {current}, cannot set {requested}"
    ) as error:
        generation.complete(ok=not ok, now=RETRIED)
    assert error.value.code == "GENERATION_ALREADY_COMPLETED"
    assert error.value.generation_id == generation.id
    assert (error.value.current, error.value.requested) == (current, requested)
    assert generation.model_dump() == before


@pytest.mark.parametrize("ok", [True, False])
def test_invalid_completion_time_leaves_state_unchanged(ok: bool) -> None:
    generation = new_generation()
    with pytest.raises(ValidationError):
        generation.complete(ok=ok, now=COMPLETED.replace(tzinfo=None))
    assert generation.status is GenerationStatus.PENDING
    assert generation.completed_at is None


@pytest.mark.parametrize("field", ["id", "user_id", "status", "completed_at"])
def test_hydrated_generation_rejects_direct_state_and_id_changes(field: str) -> None:
    generation = Generation.model_validate_json(new_generation().model_dump_json())
    previous = generation.model_dump()
    lookup = {generation: "original"}
    updates = {
        "id": UUID(int=0),
        "user_id": 2,
        "status": GenerationStatus.FAILED,
        "completed_at": COMPLETED,
    }
    with pytest.raises(ValidationError):
        setattr(generation, field, updates[field])
    assert lookup[generation] == "original"
    assert generation.model_dump() == previous
    generation.complete(ok=False, now=COMPLETED)
    reloaded = Generation.model_validate_json(generation.model_dump_json())
    assert reloaded.model_dump() == generation.model_dump()
    assert reloaded.complete(ok=False, now=RETRIED) is CompletionOutcome.ALREADY_APPLIED


@pytest.mark.parametrize(
    ("status", "timestamp"),
    [
        (GenerationStatus.PENDING, COMPLETED),
        (GenerationStatus.DONE, None),
        (GenerationStatus.FAILED, None),
    ],
)
def test_hydration_rejects_inconsistent_completion(
    status: GenerationStatus, timestamp: datetime | None
) -> None:
    fields = new_generation().model_dump()
    with pytest.raises(ValidationError):
        Generation.model_validate({**fields, "status": status, "completed_at": timestamp})
