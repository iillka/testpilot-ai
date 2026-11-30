from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.ai.cache import CachedProvider
from app.ai.factory import get_ai_provider
from app.config import Settings, get_settings
from app.db import get_db
from app.schemas.common import ErrorResponse
from app.schemas.tests import AnalysisOut
from app.services import failure_analysis

router = APIRouter(prefix="/results", tags=["results"])


@router.post(
    "/{result_id}/analyze",
    summary="Explain a failed test with AI",
    responses={
        404: {"model": ErrorResponse, "description": "No test result with this id"},
        409: {"model": ErrorResponse, "description": "The test passed"},
        429: {"model": ErrorResponse, "description": "AI rate limit or daily quota reached"},
        502: {"model": ErrorResponse, "description": "The AI's answer was invalid and was discarded"},
        503: {"model": ErrorResponse, "description": "AI not configured or unavailable"},
        504: {"model": ErrorResponse, "description": "The AI didn't answer in time"},
    },
)
async def analyze_result(
    result_id: int,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[CachedProvider, Depends(get_ai_provider)],
) -> AnalysisOut:
    return await failure_analysis.analyse_result(result_id, db, provider, settings)


@router.get("/{result_id}/analyses", summary="Stored AI analyses of a result",
            responses={404: {"model": ErrorResponse, "description": "No test result with this id"}})
def list_analyses(result_id: int, db: Annotated[Session, Depends(get_db)]) -> list[AnalysisOut]:
    return failure_analysis.list_analyses(db, result_id)
