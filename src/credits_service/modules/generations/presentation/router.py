from collections.abc import Mapping
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Response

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
from credits_service.modules.generations.presentation.dependencies import (
    get_complete_generation_handler,
    get_create_generation_handler,
)
from credits_service.modules.generations.presentation.schemas import (
    CompleteIn,
    CreateGenerationIn,
    GenerationOut,
)
from credits_service.shared_kernel.presentation.headers import IDEMPOTENT_REPLAYED_HEADER
from credits_service.shared_kernel.presentation.schemas import ProblemOut

ERROR_STATUS: Final[Mapping[str, int]] = {
    "INSUFFICIENT_CREDITS": 402,
    "GENERATION_NOT_FOUND": 404,
    "GENERATION_ALREADY_COMPLETED": 409,
}

router = APIRouter(
    prefix="/generations",
    tags=["generations"],
    responses={422: {"model": ProblemOut}, 503: {"model": ProblemOut}},
)


@router.post(
    "", status_code=201, response_model=GenerationOut, responses={402: {"model": ProblemOut}}
)
async def create_generation(
    payload: CreateGenerationIn,
    handler: Annotated[CreateGenerationHandler, Depends(get_create_generation_handler)],
) -> GenerationOut:
    generation = await handler(CreateGeneration(user_id=payload.user_id, prompt=payload.prompt))
    return GenerationOut.from_generation(generation)


@router.post(
    "/{generation_id}/complete",
    status_code=200,
    response_model=GenerationOut,
    responses={404: {"model": ProblemOut}, 409: {"model": ProblemOut}},
)
async def complete_generation(
    generation_id: UUID,
    payload: CompleteIn,
    response: Response,
    handler: Annotated[CompleteGenerationHandler, Depends(get_complete_generation_handler)],
) -> GenerationOut:
    result = await handler(CompleteGeneration(generation_id=generation_id, ok=payload.ok))
    if result.replayed:
        response.headers[IDEMPOTENT_REPLAYED_HEADER] = "true"
    return GenerationOut.from_generation(result.generation)
