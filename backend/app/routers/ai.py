from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, field_validator

from app.ai.base import AIUnavailableError
from app.ai.cache import AIStatus
from app.ai.factory import get_ai_provider, get_ai_status
from app.ai.openai_compatible_provider import describe_server
from app.config import AIProviderName, Settings
from app.services.app_settings import get_effective_settings

router = APIRouter(prefix="/ai", tags=["ai"])

AIState = Literal["mock", "ready", "unknown", "not_configured", "rate_limited", "quota_exhausted", "timeout", "invalid_output", "unavailable"]


class AIStatusOut(BaseModel):
    provider: AIProviderName
    model: str
    is_mock: bool
    key_configured: bool
    state: AIState
    message: str
    last_success_at: datetime | None
    last_checked_at: datetime | None

    @field_validator("last_success_at", "last_checked_at")
    @classmethod
    def as_utc(cls, value: datetime | None) -> datetime | None:
        return value.astimezone(UTC) if value else None


def _configured(settings: Settings) -> bool:
    if settings.ai_provider == "openai_compatible":
        return settings.openai_compat_configured
    return settings.gemini_key_configured


def _model(settings: Settings) -> str:
    if settings.ai_provider == "mock":
        return "mock"
    if settings.ai_provider == "openai_compatible":
        return settings.openai_compat_model.strip()
    return settings.gemini_model


def _describe(settings: Settings, status: AIStatus) -> tuple[AIState, str]:
    if settings.ai_provider == "mock":
        return "mock", "Mock AI is selected: canned results, always labelled as mock. No data leaves your computer."
    if settings.ai_provider == "openai_compatible":
        if not settings.openai_compat_configured:
            return "not_configured", ("No OpenAI-compatible AI configured. Set OPENAI_COMPAT_BASE_URL and OPENAI_COMPAT_MODEL in .env "
                                      "and restart the backend. Manual testing works without AI.")
        label = f"{settings.openai_compat_model.strip()} at {describe_server(str(settings.openai_compat_base_url))} is configured on the server."
    elif settings.gemini_api_key is None:
        return "not_configured", "Gemini key not configured. Add GEMINI_API_KEY to .env and restart the backend. Manual testing works without AI."
    else:
        label = "Gemini key configured on the server."
    if status.last_error_code:
        return status.last_error_code, status.last_error_message or ""  # type: ignore[return-value]
    if status.last_success_at:
        return "ready", f"{label} The last request succeeded."
    return "unknown", f"{label} Not tested yet: use Test connection."


@router.get("/status", summary="AI provider status")
async def ai_status(
    request: Request,
    settings: Annotated[Settings, Depends(get_effective_settings)],
    check: bool = False,
) -> AIStatusOut:
    if check and settings.ai_provider != "mock" and _configured(settings):
        try:
            await get_ai_provider(request, settings).check()
        except AIUnavailableError:
            pass
    status = get_ai_status(request, settings)
    state, message = _describe(settings, status)
    return AIStatusOut(
        provider=settings.ai_provider,
        model=_model(settings),
        is_mock=settings.ai_provider == "mock",
        key_configured=_configured(settings),
        state=state, message=message,
        last_success_at=status.last_success_at, last_checked_at=status.last_checked_at,
    )
