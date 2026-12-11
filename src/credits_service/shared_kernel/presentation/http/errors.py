import json
import logging
from collections.abc import Mapping

from fastapi import FastAPI, Request
from fastapi import status as http_status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from credits_service.shared_kernel.domain.errors import DomainError
from credits_service.shared_kernel.infrastructure.postgres.db_errors import is_transient
from credits_service.shared_kernel.presentation.http.schemas import ValidationIssueOut

logger = logging.getLogger(__name__)


class _ProblemResponse(JSONResponse):
    media_type = "application/problem+json"

    def render(self, content: object) -> bytes:
        # Malformed JSON keys can contain lone surrogates in validation locations.
        return json.dumps(
            content, ensure_ascii=True, allow_nan=False, separators=(",", ":")
        ).encode()


def problem_response(
    *,
    status: int,
    code: str,
    detail: str,
    headers: Mapping[str, str] | None = None,
    errors: list[ValidationIssueOut] | None = None,
) -> JSONResponse:
    content: dict[str, object] = {
        "type": "/problems/" + code.lower().replace("_", "-"),
        "title": code.replace("_", " ").capitalize(),
        "status": status,
        "detail": detail,
        "code": code,
    }
    if errors is not None:
        content["errors"] = [issue.model_dump() for issue in errors]
    return _ProblemResponse(content, status_code=status, headers=headers)


def _internal_error(exc: Exception) -> JSONResponse:
    logger.exception("Unexpected request failure", exc_info=exc)
    return problem_response(status=500, code="INTERNAL_ERROR", detail="Internal server error")


def _invalid_request(errors: list[ValidationIssueOut]) -> JSONResponse:
    return problem_response(
        status=422, code="VALIDATION_ERROR", detail="Request validation failed", errors=errors
    )


def _temporarily_busy() -> JSONResponse:
    return problem_response(
        status=503,
        code="TEMPORARILY_BUSY",
        detail="Database temporarily busy",
        headers={"Retry-After": "1"},
    )


def register_exception_handlers(app: FastAPI, status_by_code: Mapping[str, int]) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        status = status_by_code.get(exc.code)
        if status is None:
            return _internal_error(exc)
        return problem_response(status=status, code=exc.code, detail=exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return _invalid_request(
            [ValidationIssueOut.model_validate(issue) for issue in exc.errors()]
        )

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        # FastAPI wraps decoder failures such as invalid UTF-8 before model validation runs.
        if (
            exc.status_code == http_status.HTTP_400_BAD_REQUEST
            and exc.detail == "There was an error parsing the body"
            and isinstance(exc.__cause__, ValueError)
        ):
            issue = ValidationIssueOut(loc=["body"], msg="Invalid JSON body", type="json_invalid")
            return _invalid_request([issue])
        return problem_response(
            status=exc.status_code,
            code=f"HTTP_{exc.status_code}",
            detail=str(exc.detail),
            headers=exc.headers,
        )

    @app.exception_handler(DBAPIError)
    async def database_error(_request: Request, exc: DBAPIError) -> JSONResponse:
        return _temporarily_busy() if is_transient(exc) else _internal_error(exc)

    @app.exception_handler(PoolTimeoutError)
    async def pool_timeout(_request: Request, _exc: PoolTimeoutError) -> JSONResponse:
        return _temporarily_busy()

    @app.exception_handler(Exception)
    async def unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        return _internal_error(exc)
