import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.cache import AICache, AIStatus, CachedProvider
from app.ai.factory import get_ai_provider
from app.ai.mock_provider import MockProvider
from app.db import get_db
from app.models import AiAnalysis, ApiRequest, ApiResponse, AppSetting
from app.models.enums import HttpMethod
from app.routers.requests import get_request_executor
from app.services.failure_analysis import NEW_REQUEST_NOTE
from app.services.request_executor import RequestExecutor
from tests.conftest import build_app, make_settings
from tests.fakes import PUBLIC_V4, Recorder, fake_resolver
from tests.test_ai_gemini import FakeModels, api_error, provider as gemini_with
from tests.test_history import db, engine  # noqa: F401  (shared MySQL test-database fixtures)

SECRET_TOKEN = "resp-SECRET-token-456"
BODY = {"id": 1, "email": "alex.real@example.com", "role": "member", "token": SECRET_TOKEN}
ANSWER = {"summary": "The user has the member role, not admin.", "causes": ["The test expects an admin user."],
          "suggestions": ["Check which user the endpoint should return."], "confidence": 0.7}


def api(request: httpx.Request) -> httpx.Response:
    return httpx.Response(404, json={"detail": "not found"}, headers={"Content-Type": "application/json"})


@pytest.fixture
def history_id(db: Session) -> int:  # noqa: F811
    row = ApiRequest(method=HttpMethod.GET, url="https://api.example.com/users/1",
                     headers=[["Authorization", "Bearer hist-SECRET-bearer"]])
    row.response = ApiResponse(status_code=200, headers=[["content-type", "application/json"]], body=json.dumps(BODY),
                               body_kind="json", size_bytes=80, time_ms=120)
    db.add(row)
    db.commit()
    return row.id


def client_with(db: Session, ai: Any, **settings: Any) -> TestClient:  # noqa: F811
    config = make_settings(**settings)
    app = build_app(config)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_request_executor] = lambda: RequestExecutor(
        config, transport=Recorder(api).transport, resolver=fake_resolver({"api.example.com": [PUBLIC_V4]}))
    if ai is not None:
        provider = CachedProvider(ai, AICache(), AIStatus())
        app.dependency_overrides[get_ai_provider] = lambda: provider
    return TestClient(app, raise_server_exceptions=False)


def run_one(client: TestClient, history_id: int, **test: Any) -> dict:
    payload = {"request_id": history_id, "name": "User is an admin",
               "assertions": [{"type": "status_code", "expected": 200}, {"type": "field_value", "path": "$.role", "expected": "admin"}]}
    created = client.post("/api/v1/tests", json=payload | test)
    assert created.status_code == 201, created.text
    run = client.post("/api/v1/tests/run", json={"test_ids": [created.json()["id"]]})
    assert run.status_code == 200, run.text
    return run.json()["results"][0] | {"run_id": run.json()["id"]}


def analyze(client: TestClient, result_id: int) -> Any:
    return client.post(f"/api/v1/results/{result_id}/analyze")


@pytest.fixture
def gemini(db: Session) -> Iterator[tuple[TestClient, FakeModels]]:  # noqa: F811
    models = FakeModels(json.dumps(ANSWER))
    with client_with(db, gemini_with(models)) as client:
        yield client, models


def test_failed_result_is_explained_and_stored_with_provider_and_model(gemini, history_id: int, db: Session) -> None:  # noqa: F811
    client, _ = gemini
    result = run_one(client, history_id)
    assert result["passed"] is False and isinstance(result["id"], int)

    response = analyze(client, result["id"])
    assert response.status_code == 200, response.text
    out = response.json()
    assert out["summary"] == ANSWER["summary"] and out["causes"] == ANSWER["causes"]
    assert out["suggestions"] == ANSWER["suggestions"] and out["confidence"] == 0.7
    assert out["provider"] == "gemini" and out["model"] == "gemini-3.5-flash-lite" and out["is_mock"] is False
    assert out["kind"] == "failure_analysis" and out["reused"] is False and out["created_at"].endswith("Z")

    row = db.get(AiAnalysis, out["id"])
    assert row is not None and row.test_result_id == result["id"] and row.request_id == history_id and len(row.input_hash) == 64
    assert client.get(f"/api/v1/results/{result['id']}/analyses").json()[0]["id"] == out["id"]


def test_ai_never_changes_pass_or_fail(gemini, history_id: int) -> None:
    client, _ = gemini
    result = run_one(client, history_id)
    assert analyze(client, result["id"]).status_code == 200
    run = client.get(f"/api/v1/runs/{result['run_id']}").json()
    assert run["failed"] == 1 and run["results"][0]["passed"] is False


def test_only_sanitised_data_and_the_failed_rules_reach_the_ai(gemini, history_id: int) -> None:
    client, models = gemini
    analyze(client, run_one(client, history_id)["id"])
    prompt = models.calls[0]["contents"]
    for leaked in ["alex.real@example.com", SECRET_TOKEN, "hist-SECRET-bearer"]:
        assert leaked not in prompt
    assert '$.role == \\"admin\\"' in prompt and "<untrusted_data" in prompt
    assert "status == 200" not in prompt


def test_mock_analysis_is_labelled_as_mock(db: Session, history_id: int) -> None:  # noqa: F811
    with client_with(db, MockProvider()) as client:
        out = analyze(client, run_one(client, history_id)["id"]).json()
        assert out["is_mock"] is True and out["provider"] == "mock" and "mock" in out["summary"].lower()
        assert db.get(AiAnalysis, out["id"]).is_mock is True


def test_body_sharing_off_sends_only_shapes(gemini, history_id: int, db: Session) -> None:  # noqa: F811
    client, models = gemini
    db.add(AppSetting(key="send_response_bodies", value=False))
    db.commit()
    analyze(client, run_one(client, history_id)["id"])
    exchange_part = models.calls[0]["contents"].split('"test_name"')[0]
    assert '"member"' not in exchange_part and '"body_included": false' in exchange_part


def test_new_request_tests_say_what_the_ai_did_not_see(gemini, history_id: int) -> None:
    client, models = gemini
    result = run_one(client, history_id, name="Unknown user is 200", execution_mode="sends_new_request",
                     assertions=[{"type": "status_code", "expected": 200}],
                     request={"method": "GET", "url": "https://api.example.com/users/999999"})
    out = analyze(client, result["id"]).json()
    assert NEW_REQUEST_NOTE in out["notes"]
    assert "/users/{id}" in models.calls[0]["contents"]


def test_identical_input_reuses_the_stored_answer_even_after_a_restart(db: Session, history_id: int) -> None:  # noqa: F811
    models = FakeModels(json.dumps(ANSWER))
    with client_with(db, gemini_with(models)) as client:
        result_id = run_one(client, history_id)["id"]
        first = analyze(client, result_id).json()
    with client_with(db, gemini_with(models)) as client:
        second = analyze(client, result_id).json()
        assert second["reused"] is True and second["id"] == first["id"]
        assert len(client.get(f"/api/v1/results/{result_id}/analyses").json()) == 1
    assert len(models.calls) == 1


def test_passed_and_unknown_results(gemini, history_id: int) -> None:
    client, models = gemini
    passed = run_one(client, history_id, name="Returns 200", assertions=[{"type": "status_code", "expected": 200}])
    response = analyze(client, passed["id"])
    assert response.status_code == 409 and response.json()["error"]["code"] == "result_passed"
    assert analyze(client, 999_999_999).json()["error"]["code"] == "result_not_found"
    assert client.get("/api/v1/results/999999999/analyses").status_code == 404
    assert models.calls == []


@pytest.mark.parametrize("answer", [
    "not json",
    json.dumps(ANSWER | {"confidence": 2}),
    json.dumps(ANSWER | {"apply_fix": "DELETE /users"}),
    json.dumps({"summary": "", "causes": [], "suggestions": [], "confidence": 0.5}),
])
def test_invalid_ai_output_is_rejected_and_nothing_is_stored(db: Session, history_id: int, answer: str) -> None:  # noqa: F811
    with client_with(db, gemini_with(FakeModels(answer))) as client:
        result_id = run_one(client, history_id)["id"]
        response = analyze(client, result_id)
        assert response.status_code == 502 and response.json()["error"]["code"] == "ai_invalid_output"
        assert db.scalars(select(AiAnalysis).where(AiAnalysis.test_result_id == result_id)).all() == []


def test_rate_limit_and_missing_key_are_reported_clearly(db: Session, history_id: int) -> None:  # noqa: F811
    with client_with(db, gemini_with(FakeModels(error=api_error(429, "Quota exceeded per day")))) as client:
        response = analyze(client, run_one(client, history_id)["id"])
        assert response.status_code == 429 and response.json()["error"]["code"] == "ai_quota_exhausted"
    with client_with(db, None, ai_provider="gemini", gemini_api_key="") as client:
        response = analyze(client, run_one(client, history_id)["id"])
        assert response.status_code == 503 and response.json()["error"]["code"] == "ai_not_configured"
