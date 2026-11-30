from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.dashboard import DashboardOut, DashboardRange
from app.services.dashboard import dashboard_stats

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/stats", summary="Dashboard statistics")
async def stats(
    db: Annotated[Session, Depends(get_db)],
    range_: Annotated[DashboardRange, Query(alias="range")] = "7d",
    utc_offset_minutes: Annotated[int, Query(ge=-840, le=840, description="Your time zone, e.g. 240 for UTC+4")] = 0,
) -> DashboardOut:
    return await run_in_threadpool(dashboard_stats, db, range_, utc_offset_minutes)
