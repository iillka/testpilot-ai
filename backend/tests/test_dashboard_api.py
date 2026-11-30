from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AiAnalysis, ApiRequest, ApiResponse, TestCase, TestResult, TestRun
from app.models.enums import AnalysisKind, HttpMethod, TestSource, TestStatus
from app.services.dashboard import dashboard_stats, endpoint_of, make_period, percentile
from tests.conftest import build_app, make_settings
from tests.test_history import db, engine  # noqa: F401  (shared MySQL test-database fixtures)

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
BAKU = 240


def at(days: float = 0, hours: float = 0) -> datetime:
    return (NOW - timedelta(days=days, hours=hours)).replace(tzinfo=None)


def add_request(db: Session, when: datetime, url: str, status: int | None, time_ms: int = 100, method: HttpMethod = HttpMethod.GET) -> ApiRequest:
    row = ApiRequest(method=method, url=url, created_at=when)
    row.response = ApiResponse(status_code=status, time_ms=time_ms, error_code=None if status else "dns_failed")
    db.add(row)
    db.flush()
    return row


def add_run(db: Session, when: datetime, request: ApiRequest, outcomes: list[bool]) -> TestRun:
    case = TestCase(request_id=request.id, name="User is an admin", source=TestSource.MANUAL, status=TestStatus.APPROVED, assertions=[])
    run = TestRun(started_at=when, total=len(outcomes), passed=sum(outcomes), failed=len(outcomes) - sum(outcomes))
    db.add_all([case, run])
    db.flush()
    db.add_all([TestResult(run_id=run.id, test_case_id=case.id, passed=ok, expected=[], actual=[]) for ok in outcomes])
    db.flush()
    return run


def test_percentile_uses_real_values_and_handles_empty() -> None:
    assert percentile([], 95) is None
    assert percentile([100], 50) == 100
    values = list(range(1, 101))
    assert (percentile(values, 50), percentile(values, 95), percentile(values, 99)) == (50, 95, 99)


def test_ids_in_paths_are_grouped() -> None:
    assert endpoint_of("http://127.0.0.1:8001/users/2") == "127.0.0.1:8001/users/:id"
    assert endpoint_of("https://user:pw@api.example.com/orders/ord8f3a92kd01x/items/550e8400-e29b-41d4-a716-446655440000") \
        == "api.example.com/orders/:id/items/:id"
    assert endpoint_of("https://api.example.com/users/me") == "api.example.com/users/me"


def test_periods_follow_the_users_local_day() -> None:
    week = make_period("7d", NOW.replace(tzinfo=None), BAKU)
    assert week.labels == ["Nov 24", "Nov 25", "Nov 26", "Nov 27", "Nov 28", "Nov 29", "Nov 30"]
    assert week.start == datetime(2026, 11, 23, 20, 0)
    assert week.index(datetime(2026, 11, 29, 20, 30)) == 6
    assert week.index(datetime(2026, 11, 29, 19, 30)) == 5
    day = make_period("24h", NOW.replace(tzinfo=None), BAKU)
    assert len(day.labels) == 24 and day.labels[-1] == "Today 16:00" and day.labels[0] == "Yesterday 17:00"
    assert len(make_period("30d", NOW.replace(tzinfo=None), 0).labels) == 30


def test_kpis_latency_series_mix_and_deltas(db: Session) -> None:  # noqa: F811
    user = add_request(db, at(hours=1), "http://127.0.0.1:8001/users/2", 200, 40)
    add_request(db, at(hours=2), "http://127.0.0.1:8001/users/3", 404, 60)
    add_request(db, at(days=1), "http://127.0.0.1:8001/orders?page=2", 500, 900, HttpMethod.POST)
    add_request(db, at(days=2), "https://down.example.com/health", None, 0)
    add_request(db, at(days=10), "http://127.0.0.1:8001/users/9", 200, 50)
    add_run(db, at(hours=1), user, [True, False, True])
    add_run(db, at(days=9), user, [True])

    out = dashboard_stats(db, "7d", BAKU, now=NOW)

    assert out.kpis.requests.value == 4 and out.kpis.requests.delta == 300.0
    assert (out.kpis.tests.value, out.kpis.passed.value, out.kpis.failed.value) == (3, 2, 1)
    assert out.kpis.passed.delta == 100.0 and out.kpis.failed.delta is None
    assert out.success_rate == pytest.approx(2 / 3, abs=1e-4)
    assert (out.latency.p50, out.latency.avg, out.latency.p95, out.latency.p99) == (60, 333, 900, 900)
    assert out.series.labels[-1] == "Nov 30"
    assert out.series.requests[-1] == 2 and out.series.passed[-1] == 2 and out.series.failed[-1] == 1
    assert out.series.p95[-1] == 60 and out.series.p95[0] is None
    assert [(m.label, m.value, m.tone) for m in out.status_mix] == [
        ("2xx", 1, "pass"), ("4xx", 1, "warn"), ("5xx", 1, "fail"), ("No response", 1, "faint")]
    assert [(e.method, e.path, e.p95, e.count) for e in out.slowest] == [
        ("POST", "127.0.0.1:8001/orders", 900, 1), ("GET", "127.0.0.1:8001/users/:id", 60, 2)]


def test_empty_database_gives_zeros_and_no_made_up_numbers(db: Session) -> None:  # noqa: F811
    out = dashboard_stats(db, "24h", BAKU, now=NOW)
    assert out.kpis.requests.value == 0 and out.kpis.requests.delta is None
    assert out.success_rate is None and out.latency.avg is None and out.latency.p95 is None
    assert out.series.requests == [0] * 24 and out.status_mix == [] and out.slowest == [] and out.activity == []


def test_activity_feed_newest_first_with_mock_labelled_and_no_markup_injection(db: Session) -> None:  # noqa: F811
    req = add_request(db, at(hours=3), "http://127.0.0.1:8001/users/2?token=x", 200, 38)
    add_request(db, at(hours=1), "https://down.example.com/health", None)
    run = add_run(db, at(hours=2), req, [True, False])
    result = db.query(TestResult).filter_by(run_id=run.id).first()
    assert result is not None
    result.test_case.name = "Evil **bold** `code` name"
    db.add_all([
        AiAnalysis(request_id=req.id, kind=AnalysisKind.TEST_GENERATION, provider="mock", model="mock", is_mock=True,
                   summary="s", causes=[], suggestions=[{"test_case_id": 1}, {"test_case_id": 2}], input_hash="a" * 64,
                   created_at=at(hours=2.5)),
        AiAnalysis(request_id=req.id, test_result_id=result.id, kind=AnalysisKind.FAILURE_ANALYSIS, provider="gemini",
                   model="gemini-3.5-flash-lite", is_mock=False, summary="s", causes=[], suggestions=["a", "b"],
                   confidence=0.9, input_hash="b" * 64, created_at=at(hours=0.5)),
    ])
    db.flush()

    feed = dashboard_stats(db, "7d", BAKU, now=NOW).activity
    assert [item.text for item in feed] == [
        "AI explained a failure in **Evil bold code name**",
        "`GET /health` got no response",
        f"Test run **#{run.id}** finished",
        "Mock AI proposed **2 tests** for `GET /users/2`",
        "`GET /users/2` returned **200**",
    ]
    assert [item.meta for item in feed] == ["2 suggestions", "dns_failed", "1 passed · 1 failed", "awaiting review", "38 ms"]
    assert all("token" not in item.text for item in feed)


def test_endpoint_returns_stats_and_validates_input(db: Session) -> None:  # noqa: F811
    add_request(db, at(hours=1), "http://127.0.0.1:8001/users/2", 200, 40)
    db.commit()
    app = build_app(make_settings())
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app, raise_server_exceptions=False) as client:
        body = client.get("/api/v1/dashboard/stats", params={"range": "30d", "utc_offset_minutes": BAKU}).json()
        assert body["range"] == "30d" and len(body["series"]["labels"]) == 30
        assert body["activity"][0]["at"].endswith("Z")
        assert client.get("/api/v1/dashboard/stats", params={"range": "1y"}).status_code == 422
        assert client.get("/api/v1/dashboard/stats", params={"utc_offset_minutes": 2000}).status_code == 422
