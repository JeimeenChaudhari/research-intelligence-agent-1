"""RFC 7807 Problem Details exception handlers and middleware."""

import traceback
from typing import Any

import structlog
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import Settings
from app.exceptions import AppError

logger = structlog.get_logger(__name__)


def _problem_response(
    *,
    status_code: int,
    title: str,
    detail: str,
    instance: str,
    error_type: str = "about:blank",
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    """Build an RFC 7807 Problem Details JSON response."""
    payload: dict[str, Any] = {
        "type": error_type,
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": instance,
    }
    if extra:
        payload.update(extra)
    return JSONResponse(
        status_code=status_code,
        content=payload,
        media_type="application/problem+json",
    )


def register_exception_handlers(app: FastAPI, settings: Settings) -> None:
    """Register global exception handlers returning RFC 7807 Problem Details."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "Application error",
            status_code=exc.status_code,
            title=exc.title,
            path=request.url.path,
        )
        return _problem_response(
            status_code=exc.status_code,
            title=exc.title,
            detail=exc.message,
            instance=request.url.path,
            error_type=exc.error_type,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        title = "HTTP Error"
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            title = "Not Found"
        elif exc.status_code == status.HTTP_405_METHOD_NOT_ALLOWED:
            title = "Method Not Allowed"

        return _problem_response(
            status_code=exc.status_code,
            title=title,
            detail=str(exc.detail),
            instance=request.url.path,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            f"{'.'.join(str(loc) for loc in err['loc'])}: {err['msg']}" for err in exc.errors()
        ]
        return _problem_response(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Validation Error",
            detail="; ".join(errors) if errors else "Request validation failed.",
            instance=request.url.path,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "Unhandled exception",
            path=request.url.path,
            exc_type=type(exc).__name__,
            exc_info=True,
        )
        detail = "An unexpected error occurred."
        extra: dict[str, Any] | None = None
        if settings.environment == "development":
            detail = str(exc) or type(exc).__name__
            extra = {"traceback": traceback.format_exc()}

        return _problem_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            title="Internal Server Error",
            detail=detail,
            instance=request.url.path,
            extra=extra,
        )
