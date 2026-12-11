import pytest
from asyncpg.exceptions import (
    DeadlockDetectedError,
    LockNotAvailableError,
    QueryCanceledError,
    SerializationError,
    UniqueViolationError,
)
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from credits_service.shared_kernel.domain.errors import DomainError
from credits_service.shared_kernel.presentation.http.errors import register_exception_handlers

PRIVATE_DETAIL = "private connection or query details"


def error_app(error: Exception) -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app, {})

    @app.get("/operation")
    async def operation() -> None:
        raise error

    return app


async def request_error(error: Exception) -> Response:
    transport = ASGITransport(app=error_app(error), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get("/operation")


@pytest.mark.parametrize(
    "error",
    [
        DBAPIError(None, None, LockNotAvailableError(PRIVATE_DETAIL), False),
        DBAPIError(None, None, DeadlockDetectedError(PRIVATE_DETAIL), False),
        DBAPIError(None, None, QueryCanceledError(PRIVATE_DETAIL), False),
        DBAPIError(None, None, SerializationError(PRIVATE_DETAIL), False),
        PoolTimeoutError(PRIVATE_DETAIL),
    ],
    ids=["55P03", "40P01", "57014", "40001", "pool-timeout"],
)
async def test_transient_errors_return_retry_after(error: Exception) -> None:
    response = await request_error(error)
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "1"
    assert response.headers["Content-Type"] == "application/problem+json"
    problem = response.json()
    assert problem["status"] == 503
    assert problem["type"] == "/problems/temporarily-busy"
    assert problem["title"] == "Temporarily busy"
    assert problem["code"] == "TEMPORARILY_BUSY"
    assert PRIVATE_DETAIL not in response.text


@pytest.mark.parametrize(
    "error",
    [
        DomainError(PRIVATE_DETAIL),
        DBAPIError("SELECT confidential_field", None, UniqueViolationError(PRIVATE_DETAIL), False),
        RuntimeError(PRIVATE_DETAIL),
    ],
    ids=["unmapped-domain-error", "permanent-database-error", "unexpected-error"],
)
async def test_internal_error_hides_details_and_logs_traceback(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    response = await request_error(error)
    assert response.status_code == 500
    assert response.headers["Content-Type"] == "application/problem+json"
    assert response.json() == {
        "status": 500,
        "code": "INTERNAL_ERROR",
        "type": "/problems/internal-error",
        "title": "Internal error",
        "detail": "Internal server error",
    }
    assert any(
        record.exc_info is not None
        and record.exc_info[1] is error
        and record.exc_info[2] is not None
        for record in caplog.records
    )


async def test_method_not_allowed_preserves_allow_header() -> None:
    transport = ASGITransport(app=error_app(RuntimeError()))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/operation")
    assert response.status_code == 405
    assert response.headers["Allow"] == "GET"
    assert response.headers["Content-Type"] == "application/problem+json"
    assert response.json()["code"] == "HTTP_405"
