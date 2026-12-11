from collections.abc import Mapping
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query, Response

from credits_service.bootstrap.dependencies import SessionDep
from credits_service.modules.billing.application.commands import TopUp
from credits_service.modules.billing.application.queries import GetBalance, GetBalanceHandler
from credits_service.modules.billing.application.top_up import TopUpHandler
from credits_service.modules.billing.infrastructure.factory import (
    build_balance_handler,
    build_top_up_handler,
)
from credits_service.modules.billing.presentation.http.schemas import BalanceOut, TopUpIn, TopUpOut
from credits_service.shared_kernel.domain.types import MAX_BIGINT
from credits_service.shared_kernel.presentation.http.headers import IDEMPOTENT_REPLAYED_HEADER
from credits_service.shared_kernel.presentation.http.schemas import ProblemOut

ERROR_STATUS: Final[Mapping[str, int]] = {"PAYMENT_ID_CONFLICT": 409, "BALANCE_LIMIT_EXCEEDED": 409}


def get_top_up_handler(session: SessionDep) -> TopUpHandler:
    return build_top_up_handler(session)


def get_balance_handler(session: SessionDep) -> GetBalanceHandler:
    return build_balance_handler(session)


router = APIRouter(
    tags=["billing"], responses={422: {"model": ProblemOut}, 503: {"model": ProblemOut}}
)


@router.post(
    "/topup", status_code=200, response_model=TopUpOut, responses={409: {"model": ProblemOut}}
)
async def top_up(
    payload: TopUpIn,
    response: Response,
    handler: Annotated[TopUpHandler, Depends(get_top_up_handler)],
) -> TopUpOut:
    result = await handler(
        TopUp(user_id=payload.user_id, payment_id=payload.payment_id, amount=payload.amount)
    )
    if result.replayed:
        response.headers[IDEMPOTENT_REPLAYED_HEADER] = "true"
    return TopUpOut.from_entry(result.entry)


@router.get("/balance", response_model=BalanceOut)
async def get_balance(
    handler: Annotated[GetBalanceHandler, Depends(get_balance_handler)],
    user_id: Annotated[int, Query(gt=0, le=MAX_BIGINT)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[int | None, Query(gt=0, le=MAX_BIGINT)] = None,
) -> BalanceOut:
    view = await handler(GetBalance(user_id=user_id, limit=limit, cursor=cursor))
    return BalanceOut.from_view(view)
