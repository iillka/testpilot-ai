import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import AiAnalysis, ApiRequest, ApiResponse, TestResult, TestRun
from app.models.enums import AnalysisKind
from app.schemas.dashboard import (
    ActivityItem,
    DashboardOut,
    DashboardRange,
    Kpi,
    Kpis,
    Latency,
    Series,
    SlowEndpoint,
    StatusMixItem,
)

ACTIVITY_ITEMS = 6
SLOWEST_ITEMS = 5
ID_PART = re.compile(r"^(\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{16,}|(?=.*\d)[A-Za-z0-9_-]{12,})$", re.IGNORECASE)


@dataclass(frozen=True)
class Period:
    starts: list[datetime]
    labels: list[str]
    end: datetime

    @property
    def start(self) -> datetime:
        return self.starts[0]

    @property
    def previous_start(self) -> datetime:
        return self.start - (self.end - self.start)

    def index(self, at: datetime) -> int | None:
        if not self.start <= at < self.end:
            return None
        for i in range(len(self.starts) - 1, -1, -1):
            if at >= self.starts[i]:
                return i
        return None


def make_period(range_: DashboardRange, now_utc: datetime, utc_offset_minutes: int) -> Period:
    offset = timedelta(minutes=utc_offset_minutes)
    local_now = now_utc + offset
    if range_ == "24h":
        first = local_now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
        local_starts = [first + timedelta(hours=i) for i in range(24)]
        today = local_now.date()
        labels = [f"{'Today' if s.date() == today else 'Yesterday'} {s:%H}:00" for s in local_starts]
        local_end = local_starts[-1] + timedelta(hours=1)
    else:
        days = 7 if range_ == "7d" else 30
        first_day = local_now.date() - timedelta(days=days - 1)
        local_starts = [datetime.combine(first_day + timedelta(days=i), datetime.min.time()) for i in range(days)]
        labels = [f"{s:%b} {s.day}" for s in local_starts]
        local_end = local_starts[-1] + timedelta(days=1)
    return Period(starts=[s - offset for s in local_starts], labels=labels, end=local_end - offset)


def percentile(values: list[int], p: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def delta(current: int, previous: int) -> float | None:
    if previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


def endpoint_of(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return url[:120]
    segments = [":id" if ID_PART.match(s) else s for s in parts.path.split("/")]
    return f"{parts.netloc.rsplit('@', 1)[-1]}{'/'.join(segments) or '/'}"


def _plain(text: str, limit: int = 80) -> str:
    text = re.sub(r"[`*\r\n]", "", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _path_only(url: str) -> str:
    try:
        return urlsplit(url).path or "/"
    except ValueError:
        return url


def _ms(value: int) -> str:
    return f"{value / 1000:.2f} s" if value >= 1000 else f"{value} ms"


def _activity(db: Session) -> list[ActivityItem]:
    items: list[ActivityItem] = []
    requests = db.execute(
        select(ApiRequest, ApiResponse).outerjoin(ApiResponse, ApiResponse.request_id == ApiRequest.id)
        .order_by(ApiRequest.created_at.desc(), ApiRequest.id.desc()).limit(ACTIVITY_ITEMS)
    ).all()
    for req, resp in requests:
        call = f"`{req.method.value} {_plain(_path_only(req.url))}`"
        if resp is not None and resp.status_code is not None:
            items.append(ActivityItem(kind="req", text=f"{call} returned **{resp.status_code}**", meta=_ms(resp.time_ms),
                                      tone="pass" if resp.status_code < 400 else "fail", at=req.created_at))
        else:
            reason = _plain(resp.error_code or "no response") if resp else "no response"
            items.append(ActivityItem(kind="req", text=f"{call} got no response", meta=reason, tone="fail", at=req.created_at))

    for run in db.scalars(select(TestRun).order_by(TestRun.started_at.desc(), TestRun.id.desc()).limit(ACTIVITY_ITEMS)):
        meta = f"{run.passed} passed" + (f" · {run.failed} failed" if run.failed else "")
        items.append(ActivityItem(kind="run", text=f"Test run **#{run.id}** finished", meta=meta,
                                  tone="fail" if run.failed else "pass", at=run.started_at))

    analyses = db.scalars(
        select(AiAnalysis).options(selectinload(AiAnalysis.request), selectinload(AiAnalysis.test_result).selectinload(TestResult.test_case))
        .order_by(AiAnalysis.created_at.desc(), AiAnalysis.id.desc()).limit(ACTIVITY_ITEMS)
    )
    for a in analyses:
        who = "Mock AI" if a.is_mock else "AI"
        if a.kind == AnalysisKind.TEST_GENERATION and a.request is not None:
            count = len(a.suggestions)
            items.append(ActivityItem(kind="ai", text=f"{who} proposed **{count} test{'s' if count != 1 else ''}** for "
                                      f"`{a.request.method.value} {_plain(_path_only(a.request.url))}`",
                                      meta="awaiting review" if count else "nothing new", tone="ai", at=a.created_at))
        elif a.kind == AnalysisKind.FAILURE_ANALYSIS and a.test_result is not None:
            n = len(a.suggestions)
            items.append(ActivityItem(kind="ai", text=f"{who} explained a failure in **{_plain(a.test_result.test_case.name)}**",
                                      meta=f"{n} suggestion{'s' if n != 1 else ''}", tone="ai", at=a.created_at))

    items.sort(key=lambda item: item.at, reverse=True)
    return items[:ACTIVITY_ITEMS]


def dashboard_stats(db: Session, range_: DashboardRange, utc_offset_minutes: int = 0, now: datetime | None = None) -> DashboardOut:
    now_utc = (now or datetime.now(UTC)).astimezone(UTC).replace(tzinfo=None)
    period = make_period(range_, now_utc, utc_offset_minutes)
    n = len(period.starts)

    rows = db.execute(
        select(ApiRequest.created_at, ApiRequest.method, ApiRequest.url, ApiResponse.status_code, ApiResponse.time_ms)
        .outerjoin(ApiResponse, ApiResponse.request_id == ApiRequest.id)
        .where(ApiRequest.created_at >= period.previous_start, ApiRequest.created_at < period.end)
    ).all()
    requests_now = [r for r in rows if r.created_at >= period.start]
    requests_before = len(rows) - len(requests_now)

    per_bucket_requests = [0] * n
    per_bucket_times: list[list[int]] = [[] for _ in range(n)]
    times: list[int] = []
    mix = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0, "No response": 0}
    by_endpoint: dict[tuple[str, str], list[int]] = {}
    for r in requests_now:
        i = period.index(r.created_at)
        if i is None:
            continue
        per_bucket_requests[i] += 1
        if r.status_code is None:
            mix["No response"] += 1
            continue
        mix[f"{min(max(r.status_code // 100, 2), 5)}xx"] += 1
        times.append(r.time_ms)
        per_bucket_times[i].append(r.time_ms)
        by_endpoint.setdefault((r.method.value, endpoint_of(r.url)), []).append(r.time_ms)

    results = db.execute(
        select(TestRun.started_at, TestResult.passed).join(TestResult, TestResult.run_id == TestRun.id)
        .where(TestRun.started_at >= period.previous_start, TestRun.started_at < period.end)
    ).all()
    passed = [0] * n
    failed = [0] * n
    before = {"tests": 0, "passed": 0, "failed": 0}
    for started_at, ok in results:
        i = period.index(started_at)
        if i is None:
            before["tests"] += 1
            before["passed" if ok else "failed"] += 1
            continue
        (passed if ok else failed)[i] += 1

    total_passed, total_failed = sum(passed), sum(failed)
    tests_now = total_passed + total_failed
    tones = {"2xx": "pass", "3xx": "info", "4xx": "warn", "5xx": "fail", "No response": "faint"}
    slowest = sorted(
        (SlowEndpoint(method=m, path=path, p95=percentile(ts, 95) or 0, count=len(ts)) for (m, path), ts in by_endpoint.items()),
        key=lambda e: e.p95, reverse=True,
    )[:SLOWEST_ITEMS]

    return DashboardOut(
        range=range_,
        kpis=Kpis(
            requests=Kpi(value=len(requests_now), delta=delta(len(requests_now), requests_before)),
            tests=Kpi(value=tests_now, delta=delta(tests_now, before["tests"])),
            passed=Kpi(value=total_passed, delta=delta(total_passed, before["passed"])),
            failed=Kpi(value=total_failed, delta=delta(total_failed, before["failed"])),
        ),
        success_rate=round(total_passed / tests_now, 4) if tests_now else None,
        latency=Latency(p50=percentile(times, 50), avg=round(sum(times) / len(times)) if times else None,
                        p95=percentile(times, 95), p99=percentile(times, 99)),
        series=Series(labels=period.labels, requests=per_bucket_requests, passed=passed, failed=failed,
                      p95=[percentile(ts, 95) for ts in per_bucket_times]),
        status_mix=[StatusMixItem(label=k, value=v, tone=tones[k]) for k, v in mix.items() if v],  # type: ignore[arg-type]
        slowest=slowest,
        activity=_activity(db),
    )
