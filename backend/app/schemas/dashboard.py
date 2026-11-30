from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, field_validator

DashboardRange = Literal["24h", "7d", "30d"]


class Kpi(BaseModel):
    value: int
    delta: float | None


class Kpis(BaseModel):
    requests: Kpi
    tests: Kpi
    passed: Kpi
    failed: Kpi


class Latency(BaseModel):
    p50: int | None
    avg: int | None
    p95: int | None
    p99: int | None


class Series(BaseModel):
    labels: list[str]
    requests: list[int]
    passed: list[int]
    failed: list[int]
    p95: list[int | None]


class StatusMixItem(BaseModel):
    label: str
    value: int
    tone: Literal["pass", "info", "warn", "fail", "faint"]


class SlowEndpoint(BaseModel):
    method: str
    path: str
    p95: int
    count: int


class ActivityItem(BaseModel):
    kind: Literal["run", "ai", "req"]
    text: str
    meta: str
    tone: Literal["pass", "fail", "ai"]
    at: datetime

    @field_validator("at")
    @classmethod
    def as_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class DashboardOut(BaseModel):
    range: DashboardRange
    kpis: Kpis
    success_rate: float | None
    latency: Latency
    series: Series
    status_mix: list[StatusMixItem]
    slowest: list[SlowEndpoint]
    activity: list[ActivityItem]
