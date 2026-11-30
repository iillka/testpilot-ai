from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"

AppEnv = Literal["development", "test", "production"]
AIProviderName = Literal["gemini", "openai_compatible", "mock"]

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: AppEnv = "development"
    app_version: str = "0.1.0"
    frontend_origin: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:5173")

    mysql_host: str = "127.0.0.1"
    mysql_port: int = Field(default=3306, ge=1, le=65535)
    mysql_database: str = "testpilot"
    mysql_test_database: str = "testpilot_test"
    mysql_user: str = "testpilot"
    mysql_password: SecretStr

    ai_provider: AIProviderName = "gemini"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    openai_compat_base_url: AnyHttpUrl | None = None
    openai_compat_api_key: SecretStr | None = None
    openai_compat_model: str = ""
    ai_max_input_chars: int = Field(default=8000, ge=1000, le=100_000)
    ai_timeout_seconds: float = Field(default=30, gt=0, le=120)
    ai_temperature: float = Field(default=0.2, ge=0, le=1)

    request_timeout_seconds: float = Field(default=15, gt=0, le=120)
    max_response_bytes: int = Field(default=2_000_000, gt=0)
    max_redirects: int = Field(default=5, ge=0, le=20)
    follow_redirects: bool = True
    max_tests_per_run: int = Field(default=50, gt=0, le=500)
    max_request_body_bytes: int = Field(default=1_000_000, gt=0)
    rate_limit_per_minute: int = Field(default=60, gt=0, le=1000)
    max_concurrent_requests: int = Field(default=5, gt=0, le=50)
    history_max_body_bytes: int = Field(default=100_000, gt=0, le=10_000_000)
    mock_api_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:8001")

    @field_validator("gemini_api_key", "openai_compat_api_key", "openai_compat_base_url", mode="before")
    @classmethod
    def empty_key_means_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("openai_compat_base_url")
    @classmethod
    def remote_ai_needs_https(cls, value: AnyHttpUrl | None) -> AnyHttpUrl | None:
        if value is not None and value.scheme != "https" and f"[{value.host}]" not in LOOPBACK_HOSTS and value.host not in LOOPBACK_HOSTS:
            raise ValueError("OPENAI_COMPAT_BASE_URL must use https:// unless the AI runs on this computer")
        return value

    @field_validator("mock_api_url")
    @classmethod
    def mock_api_must_be_local(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        if value.host not in LOOPBACK_HOSTS:
            raise ValueError("MOCK_API_URL must point to this computer (127.0.0.1, localhost or ::1)")
        return value

    @property
    def cors_origin(self) -> str:
        return str(self.frontend_origin).rstrip("/")

    @property
    def docs_enabled(self) -> bool:
        return self.app_env != "production"

    @property
    def gemini_key_configured(self) -> bool:
        return self.gemini_api_key is not None

    @property
    def openai_compat_configured(self) -> bool:
        return self.openai_compat_base_url is not None and bool(self.openai_compat_model.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # required values come from .env
