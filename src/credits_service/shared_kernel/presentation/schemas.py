from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from credits_service.shared_kernel.domain.types import MAX_BIGINT

ApiUserId = Annotated[int, Field(gt=0, le=MAX_BIGINT)]


class StrictBody(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class ValidationIssueOut(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class ProblemOut(BaseModel):
    type: str
    title: str
    status: int
    detail: str
    code: str
    errors: list[ValidationIssueOut] | None = None
