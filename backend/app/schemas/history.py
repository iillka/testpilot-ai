from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, field_validator

from app.models.enums import AuthType, HttpMethod

StatusClass = Literal["2xx", "3xx", "4xx", "5xx", "error"]


class _UtcModel(BaseModel):
    @field_validator("created_at", mode="after", check_fields=False)
    @classmethod
    def as_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class HistoryItem(_UtcModel):
    id: int
    method: HttpMethod
    url: str
    status_code: int | None
    time_ms: int | None
    size_bytes: int | None
    error_code: str | None
    created_at: datetime


class HistoryPage(BaseModel):
    items: list[HistoryItem]
    total: int
    limit: int
    offset: int


class HistoryRequestDetail(_UtcModel):
    method: HttpMethod
    url: str
    query_params: list[tuple[str, str]]
    headers: list[tuple[str, str]]
    body: str | None
    auth_type: AuthType
    created_at: datetime


class HistoryResponseDetail(BaseModel):
    status_code: int | None
    headers: list[tuple[str, str]]
    body_kind: str
    body: str | None
    size_bytes: int
    time_ms: int
    redirects: int
    final_url: str | None
    error_code: str | None
    error_message: str | None


class HistoryDetail(BaseModel):
    id: int
    request: HistoryRequestDetail
    response: HistoryResponseDetail | None


class ClearHistoryResult(BaseModel):
    deleted: int
