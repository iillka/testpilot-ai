from typing import Annotated, Any

import httpx

from fastapi import Depends, Request

from app.ai.base import AIProvider, AIUnavailableError
from app.ai.cache import AICache, AIStatus, CachedProvider
from app.ai.gemini_provider import GeminiProvider
from app.ai.mock_provider import MockProvider
from app.ai.openai_compatible_provider import OpenAICompatibleProvider
from app.config import Settings
from app.services.app_settings import get_effective_settings


def build_provider(settings: Settings, gemini_client: Any | None = None,
                   http_transport: httpx.AsyncBaseTransport | None = None) -> AIProvider:
    if settings.ai_provider == "mock":
        return MockProvider()
    if settings.ai_provider == "openai_compatible":
        if not settings.openai_compat_configured or settings.openai_compat_base_url is None:
            raise AIUnavailableError("not_configured", "No OpenAI-compatible AI is configured on the server. Set OPENAI_COMPAT_BASE_URL "
                                     "and OPENAI_COMPAT_MODEL (and OPENAI_COMPAT_API_KEY if it needs one) in .env, then restart the backend.")
        key = settings.openai_compat_api_key.get_secret_value() if settings.openai_compat_api_key else None
        return OpenAICompatibleProvider(
            base_url=str(settings.openai_compat_base_url),
            api_key=key,
            model=settings.openai_compat_model.strip(),
            timeout_seconds=settings.ai_timeout_seconds,
            temperature=settings.ai_temperature,
            transport=http_transport,
        )
    if settings.gemini_api_key is None:
        raise AIUnavailableError("not_configured", "No Gemini key is configured on the server. Add GEMINI_API_KEY to .env "
                                 "and restart the backend, or choose the Mock AI provider. Manual testing works without AI.")
    return GeminiProvider(
        api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.gemini_model,
        timeout_seconds=settings.ai_timeout_seconds,
        temperature=settings.ai_temperature,
        client=gemini_client,
    )


def matches(provider: CachedProvider, settings: Settings) -> bool:
    if provider.name != settings.ai_provider:
        return False
    if provider.is_mock:
        return True
    if getattr(provider.inner, "temperature", None) != settings.ai_temperature:
        return False
    if settings.ai_provider == "openai_compatible":
        base = str(settings.openai_compat_base_url or "").rstrip("/")
        return provider.model == settings.openai_compat_model.strip() and getattr(provider.inner, "base_url", None) == base
    return provider.model == settings.gemini_model


def get_ai_status(request: Request, settings: Annotated[Settings, Depends(get_effective_settings)]) -> AIStatus:
    state = request.app.state
    provider: CachedProvider | None = getattr(state, "ai_provider", None)
    if provider is not None and not matches(provider, settings):
        return AIStatus()
    if not hasattr(state, "ai_status"):
        state.ai_status = AIStatus()
    status: AIStatus = state.ai_status
    return status


def get_ai_provider(request: Request, settings: Annotated[Settings, Depends(get_effective_settings)]) -> CachedProvider:
    state = request.app.state
    provider: CachedProvider | None = getattr(state, "ai_provider", None)
    if provider is not None and not matches(provider, settings):
        provider = None
        state.ai_status = AIStatus()
    if provider is None:
        status = get_ai_status(request, settings)
        try:
            inner = build_provider(settings)
        except AIUnavailableError as exc:
            status.failure(exc)
            raise
        provider = CachedProvider(inner, AICache(), status)
        state.ai_provider = provider
    return provider
