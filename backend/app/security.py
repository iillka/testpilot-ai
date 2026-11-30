from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.config import Settings

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
TEST_HOST = "testserver"
CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

Middleware = Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def host_name(value: str) -> str:
    value = value.strip().lower()
    if value.startswith("["):
        return value[1:value.find("]")] if "]" in value else value
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def allowed_origins(settings: Settings, host_header: str) -> set[str]:
    port = urlsplit(f"http://{host_header}").port
    own = {f"http://{name}:{port}" if port else f"http://{name}" for name in ("127.0.0.1", "localhost", "[::1]")}
    return {settings.cors_origin, *own}


def cross_site_guard(settings: Settings) -> Middleware:
    local = LOCAL_HOSTS | ({TEST_HOST} if settings.app_env == "test" else set())

    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        host = request.headers.get("host", "")
        if host_name(host) not in local:
            return _error(400, "invalid_host", "This API only answers requests addressed to 127.0.0.1 or localhost.")
        origin = request.headers.get("origin")
        if request.method in CHANGING_METHODS and origin is not None and origin.rstrip("/") not in allowed_origins(settings, host):
            return _error(403, "cross_site_request", "Requests that change data are only accepted from the TestPilot app.")
        return await call_next(request)

    return guard
