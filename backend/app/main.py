from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import Settings, get_settings
from app.errors import register_error_handlers
from app.routers import ai, dashboard, health, requests, results, tests
from app.routers import settings as settings_router
from app.schemas.common import ErrorResponse
from app.security import cross_site_guard
from app.services.limits import RequestLimiter

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    app = FastAPI(
        title="TestPilot AI API",
        version=settings.app_version,
        description="Local API for sending HTTP requests, generating tests with AI and running them deterministically.",
        docs_url="/docs" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        redoc_url=None,
        responses={500: {"model": ErrorResponse, "description": "Unexpected server error"}},
    )

    app.dependency_overrides[get_settings] = lambda: settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.cors_origin],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    app.middleware("http")(cross_site_guard(settings))

    register_error_handlers(app)
    app.state.request_limiter = RequestLimiter(settings.rate_limit_per_minute, settings.max_concurrent_requests)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(requests.router, prefix=API_PREFIX)
    app.include_router(tests.router, prefix=API_PREFIX)
    app.include_router(ai.router, prefix=API_PREFIX)
    app.include_router(results.router, prefix=API_PREFIX)
    app.include_router(dashboard.router, prefix=API_PREFIX)
    app.include_router(settings_router.router, prefix=API_PREFIX)
    return app
