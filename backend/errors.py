import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class ProviderError(AppError):
    pass


class RateLimitError(ProviderError):
    pass


def _payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    error = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"error": error}


def register_error_handlers(app: FastAPI) -> None:
    """Set up JSON errors with a code, message and optional details.

    Keep application and HTTP status codes. Validation errors use 422,
    database failures use 503 and unexpected exceptions use 500.
    """
    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(HTTPException)
    async def http_error_handler(_request: Request, exc: HTTPException):
        if isinstance(exc.detail, dict):
            message = exc.detail.get("message", "Request failed")
            details = exc.detail
        else:
            message = str(exc.detail)
            details = None
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload("http_error", message, details),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        """Return field errors without the validator context, which can contain exceptions."""
        safe_errors = []
        for error in exc.errors():
            if request.url.path == "/exchange_public_token":
                safe_errors.append({"loc": ["body"], "msg": "Invalid Plaid Link response"})
                break
            if request.url.path.startswith(("/personal/", "/auth/windows-session")):
                # A validation error must never echo a file, account details or launch secret.
                safe_errors.append({"loc": ["body"], "msg": "Invalid desktop request"})
                break
            safe_errors.append({key: value for key, value in error.items() if key != "ctx"})
        return JSONResponse(
            status_code=422,
            content=_payload(
                "validation_error",
                "Request validation failed",
                safe_errors,
            ),
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error_handler(_request: Request, exc: SQLAlchemyError):
        logger.exception("Database operation failed", exc_info=exc)
        return JSONResponse(
            status_code=503,
            content=_payload(
                "database_unavailable",
                "The database is temporarily unavailable",
            ),
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled API error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=_payload("internal_error", "An unexpected error occurred"),
        )
