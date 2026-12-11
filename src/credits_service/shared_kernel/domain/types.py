from typing import Annotated, Final

from pydantic import Field

MAX_BIGINT: Final = 2**63 - 1

UserId = Annotated[int, Field(gt=0, le=MAX_BIGINT)]
Credits = Annotated[int, Field(ge=0, le=MAX_BIGINT)]
PositiveCredits = Annotated[int, Field(gt=0, le=MAX_BIGINT)]
