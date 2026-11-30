import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.ai.cache import AICache, AIStatus, CachedProvider
from app.config import Settings
from app.db import get_db
from app.models import ApiRequest, ApiResponse, AppSetting
from app.models.enums import HttpMethod
from app.services.app_settings import get_effective_settings
from app.services.request_executor import RequestExecutor
from app.schemas.requests import ExecuteRequest
from tests.conftest import build_app, make_settings
from tests.fakes import PUBLIC_V4, Recorder, fake_resolver, run
from tests.test_ai_gemini import FakeModels, provider as gemini_with
from tests.test_history import db, engine  # noqa: F401  (shared MySQL test-database fixtures)

KEY = "test-key-not-real-123"


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:  # noqa: F811
    app = build_app(make_settings(gemini_api_key=KEY, ai_provider="gemini", request_timeout_seconds=15))
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def put(client: TestClient, **change: object) -> httpx.Response:
    return client.put("/api/v1/settings", json=change)


def test_defaults_come_from_env_and_the_key_never_leaves_the_server(client: TestClient) -> None:
    response = client.get("/api/v1/settings")
    body = response.json()
    assert body == {
        "ai_provider": "gemini", "gemini_model": "gemini-3.5-flash-lite", "ai_temperature": 0.2, "send_response_bodies": True,
        "request_timeout_ms": 15000, "follow_redirects": True, "default_headers": [],
        "gemini_models": ["gemini-3.5-flash-lite", "gemini-3.6-flash"], "key_configured": True, "verify_ssl": True,
        "compatible_configured": False, "compatible_model": None, "compatible_server": None,
    }
    assert KEY not in response.text


def test_partial_updates_are_saved_and_the_rest_is_kept(client: TestClient, db: Session) -> None:  # noqa: F811
    out = put(client, gemini_model="gemini-3.6-flash", request_timeout_ms=5000,
              default_headers=[{"enabled": True, "key": "Accept", "value": "application/json"}]).json()
    assert out["gemini_model"] == "gemini-3.6-flash" and out["request_timeout_ms"] == 5000 and out["ai_temperature"] == 0.2
    again = client.get("/api/v1/settings").json()
    assert again["default_headers"] == [{"enabled": True, "key": "Accept", "value": "application/json"}]
    assert db.get(AppSetting, "request_timeout_ms").value == 5000
    assert put(client, send_response_bodies=None).json()["send_response_bodies"] is True


@pytest.mark.parametrize(("change", "why"), [
    ({"gemini_model": "gemini-3.6-pro"}, "free-tier"),
    ({"request_timeout_ms": 999}, ""), ({"request_timeout_ms": 60001}, ""),
    ({"ai_temperature": 1.5}, ""),
    ({"ai_provider": "openai"}, ""),
    ({"gemini_api_key": "AIza-should-not-be-settable"}, ""),
    ({"default_headers": [{"key": "Authorization", "value": "Bearer abc"}]}, "credential"),
    ({"default_headers": [{"key": "X-Trace", "value": "Bearer eyJhbGciOiJIUzI1NiJ9.e30.abcdefghijk"}]}, "token or key"),
    ({"default_headers": [{"key": "Host", "value": "evil.example"}]}, "set by TestPilot"),
])
def test_invalid_settings_are_rejected(client: TestClient, change: dict, why: str) -> None:
    response = client.put("/api/v1/settings", json=change)
    assert response.status_code == 422 and why in response.json()["error"]["message"]
    assert "AIza" not in response.text and "eyJ" not in response.text and "Bearer abc" not in response.text


def test_a_malformed_stored_value_is_ignored(client: TestClient, db: Session) -> None:  # noqa: F811
    db.add_all([AppSetting(key="send_response_bodies", value="nope"), AppSetting(key="gemini_model", value=42),
                AppSetting(key="request_timeout_ms", value=2500)])
    db.commit()
    body = client.get("/api/v1/settings").json()
    assert body["send_response_bodies"] is True and body["gemini_model"] == "gemini-3.5-flash-lite" and body["request_timeout_ms"] == 2500


def test_timeout_and_redirect_choice_reach_the_request_executor(client: TestClient, db: Session) -> None:  # noqa: F811
    put(client, request_timeout_ms=2000, follow_redirects=False)
    effective = get_effective_settings(db, make_settings(gemini_api_key=KEY))
    assert effective.request_timeout_seconds == 2.0 and effective.follow_redirects is False
    assert effective.gemini_api_key is not None


def test_follow_redirects_off_returns_the_redirect_itself() -> None:
    recorder = Recorder(lambda request: httpx.Response(302, headers={"Location": "https://api.example.com/next"}))
    executor = RequestExecutor(make_settings(follow_redirects=False), transport=recorder.transport,
                               resolver=fake_resolver({"api.example.com": [PUBLIC_V4]}))
    result = run(executor.execute(ExecuteRequest(method="GET", url="https://api.example.com/start")))
    assert result.response is not None and result.response.status == 302 and result.redirects == 0
    assert len(recorder.requests) == 1


def test_choosing_mock_ai_applies_to_the_next_ai_request(client: TestClient, db: Session) -> None:  # noqa: F811
    row = ApiRequest(method=HttpMethod.GET, url="http://127.0.0.1:8001/users/2")
    row.response = ApiResponse(status_code=200, headers=[["content-type", "application/json"]], body='{"id": 2}', body_kind="json", time_ms=10)
    db.add(row)
    db.commit()
    put(client, ai_provider="mock")
    status = client.get("/api/v1/ai/status").json()
    assert status["provider"] == "mock" and status["is_mock"] is True and status["state"] == "mock"
    out = client.post("/api/v1/tests/generate", json={"request_id": row.id}).json()
    assert out["provider"] == "mock" and out["is_mock"] is True and all(c["test"]["is_mock"] for c in out["created"])


def test_changing_the_model_uses_a_new_provider_with_a_fresh_status(db: Session) -> None:  # noqa: F811
    app = build_app(make_settings(gemini_api_key=KEY, ai_provider="gemini"))
    app.dependency_overrides[get_db] = lambda: db
    status = AIStatus()
    status.success()
    app.state.ai_status = status
    app.state.ai_provider = CachedProvider(gemini_with(FakeModels()), AICache(), status)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        assert test_client.get("/api/v1/ai/status").json()["state"] == "ready"
        put(test_client, gemini_model="gemini-3.6-flash")
        after = test_client.get("/api/v1/ai/status").json()
        assert after["model"] == "gemini-3.6-flash" and after["state"] == "unknown" and after["last_success_at"] is None


def test_a_database_problem_falls_back_to_the_env_settings() -> None:
    broken = Session(bind=create_engine("sqlite://", poolclass=StaticPool))
    env = make_settings(request_timeout_seconds=7)
    effective = get_effective_settings(broken, env)
    assert isinstance(effective, Settings) and effective.request_timeout_seconds == 7


def test_settings_never_store_the_key(client: TestClient, db: Session) -> None:  # noqa: F811
    put(client, ai_temperature=0.4, request_timeout_ms=3000)
    stored = {row.key: row.value for row in db.query(AppSetting).all()}
    assert KEY not in json.dumps(stored) and "gemini_api_key" not in stored
