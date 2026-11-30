from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.requests import HeaderIn
from app.services.redaction import is_sensitive_name, redact_text

GEMINI_FREE_MODELS: tuple[str, ...] = ("gemini-3.5-flash-lite", "gemini-3.6-flash")
MAX_DEFAULT_HEADERS = 20


def _no_credentials(headers: list[HeaderIn]) -> list[HeaderIn]:
    for header in headers:
        if header.key and is_sensitive_name(header.key):
            raise ValueError(f"{header.key} looks like a credential. Default headers are saved, so give credentials per request instead")
        if redact_text(header.value) != header.value:
            raise ValueError(f"the value of {header.key} looks like a token or key. Default headers are saved, so give credentials per request instead")
    return headers


class UserSettings(BaseModel):
    ai_provider: Literal["gemini", "openai_compatible", "mock"]
    gemini_model: str
    ai_temperature: float = Field(ge=0, le=1)
    send_response_bodies: bool
    request_timeout_ms: int = Field(ge=1000, le=60_000)
    follow_redirects: bool
    default_headers: list[HeaderIn] = Field(default_factory=list, max_length=MAX_DEFAULT_HEADERS)

    @field_validator("default_headers")
    @classmethod
    def no_credentials(cls, headers: list[HeaderIn]) -> list[HeaderIn]:
        return _no_credentials(headers)


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ai_provider: Literal["gemini", "openai_compatible", "mock"] | None = None
    gemini_model: str | None = None
    ai_temperature: float | None = Field(default=None, ge=0, le=1)
    send_response_bodies: bool | None = None
    request_timeout_ms: int | None = Field(default=None, ge=1000, le=60_000)
    follow_redirects: bool | None = None
    default_headers: list[HeaderIn] | None = Field(default=None, max_length=MAX_DEFAULT_HEADERS)

    @field_validator("gemini_model")
    @classmethod
    def free_model_only(cls, model: str | None) -> str | None:
        if model is not None and model not in GEMINI_FREE_MODELS:
            raise ValueError(f"only free-tier models can be used: {', '.join(GEMINI_FREE_MODELS)}")
        return model

    @field_validator("default_headers")
    @classmethod
    def no_credentials(cls, headers: list[HeaderIn] | None) -> list[HeaderIn] | None:
        return None if headers is None else _no_credentials(headers)


class SettingsOut(UserSettings):
    gemini_models: list[str]
    key_configured: bool
    compatible_configured: bool
    compatible_model: str | None
    compatible_server: str | None
    verify_ssl: Literal[True] = True
