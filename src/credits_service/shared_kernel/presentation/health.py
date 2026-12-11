from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession


def build_health_router(
    session_dependency: Callable[[Request], AsyncIterator[AsyncSession]],
) -> APIRouter:
    router = APIRouter(prefix="/health", tags=["health"])

    @router.get("/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/ready", response_model=dict[str, str])
    async def ready(
        session: Annotated[AsyncSession, Depends(session_dependency)],
    ) -> dict[str, str] | JSONResponse:
        try:
            await session.execute(text("SELECT 1"))
        except (OSError, SQLAlchemyError):
            return JSONResponse(
                status_code=503,
                media_type="application/problem+json",
                content={
                    "type": "/problems/database-unavailable",
                    "title": "Database unavailable",
                    "status": 503,
                    "detail": "Database unavailable",
                    "code": "DATABASE_UNAVAILABLE",
                },
            )
        return {"status": "ok"}

    return router
