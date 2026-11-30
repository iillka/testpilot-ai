import logging
from typing import Annotated, Any

from fastapi import Depends
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models import AppSetting
from app.ai.openai_compatible_provider import describe_server
from app.schemas.settings import GEMINI_FREE_MODELS, SettingsOut, SettingsUpdate, UserSettings

logger = logging.getLogger("testpilot")

SEND_RESPONSE_BODIES = "send_response_bodies"
USER_KEYS: tuple[str, ...] = tuple(UserSettings.model_fields)


def get_bool(db: Session, key: str, default: bool) -> bool:
    row = db.get(AppSetting, key)
    return row.value if row is not None and isinstance(row.value, bool) else default


def send_response_bodies(db: Session) -> bool:
    return get_bool(db, SEND_RESPONSE_BODIES, default=True)


def defaults(settings: Settings) -> UserSettings:
    return UserSettings(
        ai_provider=settings.ai_provider,
        gemini_model=settings.gemini_model,
        ai_temperature=settings.ai_temperature,
        send_response_bodies=True,
        request_timeout_ms=min(60_000, max(1000, round(settings.request_timeout_seconds * 1000))),
        follow_redirects=settings.follow_redirects,
        default_headers=[],
    )


def get_user_settings(db: Session, settings: Settings) -> UserSettings:
    values: dict[str, Any] = defaults(settings).model_dump(mode="json")
    for row in db.scalars(select(AppSetting).where(AppSetting.key.in_(USER_KEYS))):
        try:
            candidate = UserSettings.model_validate({**values, row.key: row.value})
        except ValidationError:
            logger.warning("Ignoring an invalid stored value for setting %s", row.key)
            continue
        values[row.key] = candidate.model_dump(mode="json")[row.key]
    return UserSettings.model_validate(values)


def update_user_settings(db: Session, settings: Settings, change: SettingsUpdate) -> UserSettings:
    for key, value in change.model_dump(mode="json", exclude_unset=True).items():
        if value is None:
            continue
        row = db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=value))
        else:
            row.value = value
    db.commit()
    return get_user_settings(db, settings)


def settings_out(user: UserSettings, settings: Settings) -> SettingsOut:
    models = list(GEMINI_FREE_MODELS) if user.gemini_model in GEMINI_FREE_MODELS else [user.gemini_model, *GEMINI_FREE_MODELS]
    return SettingsOut(
        **user.model_dump(),
        gemini_models=models,
        key_configured=settings.gemini_key_configured,
        compatible_configured=settings.openai_compat_configured,
        compatible_model=settings.openai_compat_model.strip() or None,
        compatible_server=describe_server(str(settings.openai_compat_base_url)) if settings.openai_compat_base_url else None,
    )


def effective_settings(user: UserSettings, settings: Settings) -> Settings:
    return settings.model_copy(update={
        "ai_provider": user.ai_provider,
        "gemini_model": user.gemini_model,
        "ai_temperature": user.ai_temperature,
        "request_timeout_seconds": user.request_timeout_ms / 1000,
        "follow_redirects": user.follow_redirects,
    })


def get_effective_settings(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Settings:
    try:
        return effective_settings(get_user_settings(db, settings), settings)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("Could not read user settings (%s); using the .env values", type(exc).__name__)
        return settings
