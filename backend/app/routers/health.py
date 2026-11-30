from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Engine

from app.config import Settings, get_settings
from app.db import database_is_reachable, get_engine
from app.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", summary="Health check")
async def health(
    settings: Annotated[Settings, Depends(get_settings)],
    engine: Annotated[Engine, Depends(get_engine)],
) -> HealthResponse:
    database_ok = await run_in_threadpool(database_is_reachable, engine)
    return HealthResponse(
        status="ok" if database_ok else "degraded",
        version=settings.app_version,
        environment=settings.app_env,
        database="ok" if database_ok else "unavailable",
    )
