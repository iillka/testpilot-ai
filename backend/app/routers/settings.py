from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.schemas.common import ErrorResponse
from app.schemas.settings import SettingsOut, SettingsUpdate
from app.services import app_settings

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", summary="Current settings")
def read_settings(db: Annotated[Session, Depends(get_db)], settings: Annotated[Settings, Depends(get_settings)]) -> SettingsOut:
    return app_settings.settings_out(app_settings.get_user_settings(db, settings), settings)


@router.put("", summary="Change settings", responses={422: {"model": ErrorResponse, "description": "Invalid value"}})
def change_settings(
    change: SettingsUpdate,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SettingsOut:
    return app_settings.settings_out(app_settings.update_user_settings(db, settings, change), settings)
