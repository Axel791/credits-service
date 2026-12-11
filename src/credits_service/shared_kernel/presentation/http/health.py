from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from credits_service.shared_kernel.presentation.http.errors import problem_response
from credits_service.shared_kernel.presentation.http.schemas import ProblemOut


def build_health_router(
    session_dependency: Callable[[Request], AsyncIterator[AsyncSession]],
) -> APIRouter:
    router = APIRouter(prefix="/health", tags=["health"])

    @router.get("/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/ready", response_model=dict[str, str], responses={503: {"model": ProblemOut}})
    async def ready(
        session: Annotated[AsyncSession, Depends(session_dependency)],
    ) -> dict[str, str] | JSONResponse:
        try:
            await session.execute(text("SELECT 1"))
        except (OSError, SQLAlchemyError):
            return problem_response(
                status=503, code="DATABASE_UNAVAILABLE", detail="Database unavailable"
            )
        return {"status": "ok"}

    return router
