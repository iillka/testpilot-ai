import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("testpilot")

HTTP_ERROR_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    429: "rate_limited",
}


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def error_response(status_code: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": {"code": code, "message": message}}, headers=headers)


def _field_path(location: tuple[int | str, ...]) -> str:
    parts = [str(p) for p in location]
    if parts and parts[0] in {"body", "query", "path", "header", "cookie"}:
        parts = parts[1:]
    return ".".join(parts) or "request"


async def handle_app_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return error_response(exc.status_code, exc.code, exc.message)


async def handle_http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = HTTP_ERROR_CODES.get(exc.status_code, "http_error")
    message = exc.detail if isinstance(exc.detail, str) else "The request could not be processed."
    return error_response(exc.status_code, code, message, headers=getattr(exc, "headers", None))


async def handle_validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    problems = [f"{_field_path(tuple(e.get('loc', ())))}: {e.get('msg', 'invalid value')}" for e in exc.errors()[:5]]
    message = "Invalid request. " + "; ".join(problems) if problems else "Invalid request."
    return error_response(status.HTTP_422_UNPROCESSABLE_CONTENT, "validation_error", message)


AI_ERROR_STATUS = {"not_configured": 503, "rate_limited": 429, "quota_exhausted": 429, "timeout": 504,
                   "invalid_output": 502, "unavailable": 503}


async def handle_ai_error(_: Request, exc: Exception) -> JSONResponse:
    from app.ai.base import AIUnavailableError

    assert isinstance(exc, AIUnavailableError)
    return error_response(AI_ERROR_STATUS.get(exc.code, 503), f"ai_{exc.code}", exc.message)


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled %s on %s %s", type(exc).__name__, request.method, request.url.path, exc_info=exc)
    return error_response(status.HTTP_500_INTERNAL_SERVER_ERROR, "internal_error", "Something went wrong on the server.")


def register_error_handlers(app: FastAPI) -> None:
    from app.ai.base import AIUnavailableError

    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(AIUnavailableError, handle_ai_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
