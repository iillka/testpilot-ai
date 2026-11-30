import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.cache import AICache, AIStatus, CachedProvider
from app.ai.factory import get_ai_provider
from app.ai.mock_provider import MockProvider
from app.db import get_db
from app.models import AiAnalysis, ApiRequest, ApiResponse, AppSetting, TestCase
from app.models.enums import AnalysisKind, HttpMethod
from app.services.test_generation import rebuild_on_original_host
from tests.conftest import build_app, make_settings
from tests.test_ai_gemini import FakeModels, provider as gemini_with
from tests.test_history import db, engine  # noqa: F401  (shared MySQL test-database fixtures)

SECRET_TOKEN = "resp-SECRET-token-123"
FAKE_GOOGLE_KEY = "AIza" + "SyA1234567890abcdefghijklmnopqrstu"
BODY = {"id": 1, "email": "alex.real@example.com", "role": "admin", "token": SECRET_TOKEN}

GOOD = {"tests": [
    {"name": "Returns 200", "category": "normal", "execution_mode": "validates_existing_response",
     "assertions": [{"type": "status_code", "operator": "equals", "expected": 200}], "rationale": "The saved response was 200."},
    {"name": "Role is a string", "category": "edge", "execution_mode": "validates_existing_response",
     "assertions": [{"type": "field_type", "path": "$.role", "expected": "string"}]},
    {"name": "Unknown user is 404", "category": "negative", "execution_mode": "sends_new_request",
     "assertions": [{"type": "status_code", "expected": 404}],
     "request": {"method": "GET", "url": "http://localhost:8001/users/999999?verbose=1"}, "rationale": "A missing id should be 404."},
]}


@pytest.fixture
def history_id(db: Session) -> int:  # noqa: F811
    row = ApiRequest(method=HttpMethod.GET, url="https://api.example.com/users/1?key=abc123",
                     headers=[["Authorization", "Bearer hist-SECRET-bearer"], ["Accept", "application/json"]])
    row.response = ApiResponse(status_code=200, headers=[["content-type", "application/json"]], body=json.dumps(BODY),
                               body_kind="json", size_bytes=80, time_ms=120)
    db.add(row)
    db.commit()
    return row.id


def make_client(db: Session, ai: Any, **settings: Any) -> Iterator[TestClient]:  # noqa: F811
    app = build_app(make_settings(**settings))
    app.dependency_overrides[get_db] = lambda: db
    if ai is not None:
        app.dependency_overrides[get_ai_provider] = lambda: CachedProvider(ai, AICache(), AIStatus())
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def gemini(db: Session) -> Iterator[tuple[TestClient, FakeModels]]:  # noqa: F811
    models = FakeModels(json.dumps(GOOD))
    shared = CachedProvider(gemini_with(models), AICache(), AIStatus())
    app = build_app(make_settings())
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_ai_provider] = lambda: shared
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, models


def generate(client: TestClient, request_id: int, **extra: Any) -> Any:
    return client.post("/api/v1/tests/generate", json={"request_id": request_id, **extra})


def test_valid_proposals_are_saved_as_pending_with_an_analysis_record(gemini, history_id: int, db: Session) -> None:  # noqa: F811
    client, _ = gemini
    response = generate(client, history_id)
    assert response.status_code == 201, response.text
    out = response.json()
    assert out["provider"] == "gemini" and out["is_mock"] is False and out["model"] == "gemini-3.5-flash-lite"
    assert [c["test"]["name"] for c in out["created"]] == ["Returns 200", "Role is a string", "Unknown user is 404"]
    assert all(c["test"]["status"] == "pending" and c["test"]["source"] == "ai" and c["test"]["is_mock"] is False for c in out["created"])
    assert out["created"][0]["rationale"] == "The saved response was 200."
    assert out["discarded"] == 0 and out["duplicates"] == 0 and out["body_included"] is True

    analysis = db.get(AiAnalysis, out["analysis_id"])
    assert analysis is not None and analysis.kind == AnalysisKind.TEST_GENERATION and analysis.is_mock is False
    assert analysis.provider == "gemini" and len(analysis.input_hash) == 64
    assert analysis.suggestions[2] == {"test_case_id": out["created"][2]["test"]["id"], "rationale": "A missing id should be 404.",
                                       "fails_on_saved_response": []}
    assert [c["fails_on_saved_response"] for c in out["created"]] == [[], [], []]


def test_rules_that_already_fail_on_the_saved_response_are_flagged_not_changed(db: Session, history_id: int) -> None:  # noqa: F811
    proposal = {"tests": [{"name": "Field types", "category": "edge", "execution_mode": "validates_existing_response",
                           "assertions": [{"type": "field_type", "path": "$.id", "expected": "string"},
                                          {"type": "field_type", "path": "$.role", "expected": "string"}]}]}
    for client in make_client(db, gemini_with(FakeModels(json.dumps(proposal)))):
        created = generate(client, history_id).json()["created"][0]
        assert len(created["fails_on_saved_response"]) == 1 and "$.id" in created["fails_on_saved_response"][0]
        assert created["test"]["rules"] == ["type($.id) == string", "type($.role) == string"]
        assert created["test"]["status"] == "pending"


def test_nothing_secret_or_personal_reaches_the_ai(gemini, history_id: int) -> None:
    client, models = gemini
    generate(client, history_id, documentation="Contact alex.real@example.com. Admin key: " + FAKE_GOOGLE_KEY)
    prompt = models.calls[0]["contents"]
    for leaked in ["alex.real@example.com", SECRET_TOKEN, "hist-SECRET-bearer", "abc123", "AIzaSy"]:
        assert leaked not in prompt
    assert "<untrusted_data" in prompt and '"role": "admin"' in prompt


def test_body_sharing_off_sends_only_the_shape(gemini, history_id: int, db: Session) -> None:  # noqa: F811
    client, models = gemini
    db.add(AppSetting(key="send_response_bodies", value=False))
    db.commit()
    out = generate(client, history_id).json()
    assert out["body_included"] is False
    assert '"admin"' not in models.calls[0]["contents"]


def test_a_malformed_setting_never_turns_protection_off(gemini, history_id: int, db: Session) -> None:  # noqa: F811
    client, models = gemini
    db.add(AppSetting(key="send_response_bodies", value="yes please"))
    db.commit()
    assert generate(client, history_id).status_code == 201
    assert "alex.real@example.com" not in models.calls[0]["contents"]


def test_mock_results_are_labelled_as_mock(db: Session, history_id: int) -> None:  # noqa: F811
    for client in make_client(db, MockProvider()):
        out = generate(client, history_id).json()
        assert out["is_mock"] is True and out["provider"] == "mock" and out["created"]
        assert all(c["test"]["is_mock"] is True for c in out["created"])
        assert db.get(AiAnalysis, out["analysis_id"]).is_mock is True


@pytest.mark.parametrize("answer", [
    "not json at all",
    json.dumps({"tests": []}),
    json.dumps({"tests": [{"name": "x", "category": "normal", "assertions": [{"type": "run_code", "code": "rm -rf /"}]}]}),
    json.dumps({"tests": GOOD["tests"], "extra": "field"}),
])
def test_invalid_ai_output_is_rejected_and_nothing_is_saved(db: Session, history_id: int, answer: str) -> None:  # noqa: F811
    for client in make_client(db, gemini_with(FakeModels(answer))):
        response = generate(client, history_id)
        assert response.status_code == 502 and response.json()["error"]["code"] == "ai_invalid_output"
        assert db.scalars(select(TestCase).where(TestCase.request_id == history_id)).all() == []
        assert db.scalars(select(AiAnalysis).where(AiAnalysis.request_id == history_id)).all() == []


def test_unsafe_or_unusable_proposals_are_dropped_and_counted(db: Session, history_id: int) -> None:  # noqa: F811
    proposals = {"tests": [
        GOOD["tests"][0],
        {"name": "Placeholder id", "category": "negative", "execution_mode": "sends_new_request",
         "assertions": [{"type": "status_code", "expected": 404}], "request": {"method": "GET", "url": "/users/{id}"}},
        {"name": "Placeholder query", "category": "negative", "execution_mode": "sends_new_request",
         "assertions": [{"type": "status_code", "expected": 400}], "request": {"method": "GET", "url": "/users?email=<email>"}},
        {"name": "Credential header", "category": "negative", "execution_mode": "sends_new_request",
         "assertions": [{"type": "status_code", "expected": 401}],
         "request": {"method": "GET", "url": "/users/2", "headers": [{"key": "Authorization", "value": "Bearer made-up"}]}},
        {"name": "Password in body", "category": "negative", "execution_mode": "sends_new_request",
         "assertions": [{"type": "status_code", "expected": 400}],
         "request": {"method": "POST", "url": "/login", "body": "{\"password\": \"hunter2\"}"}},
        {"name": "Invalid rule", "category": "edge", "assertions": [{"type": "status_code", "expected": "two hundred"}]},
    ]}
    for client in make_client(db, gemini_with(FakeModels(json.dumps(proposals)))):
        out = generate(client, history_id).json()
        assert [c["test"]["name"] for c in out["created"]] == ["Returns 200"]
        assert out["discarded"] == 5


def test_ai_errors_are_reported_clearly(db: Session, history_id: int) -> None:  # noqa: F811
    from tests.test_ai_gemini import api_error

    for client in make_client(db, gemini_with(FakeModels(error=api_error(429, "Quota exceeded per minute")))):
        response = generate(client, history_id)
        assert response.status_code == 429 and response.json()["error"]["code"] == "ai_rate_limited"


def test_gemini_without_a_key_is_not_configured_and_never_silently_mock(db: Session, history_id: int) -> None:  # noqa: F811
    for client in make_client(db, None, ai_provider="gemini", gemini_api_key=""):
        response = generate(client, history_id)
        assert response.status_code == 503 and response.json()["error"]["code"] == "ai_not_configured"


def test_unknown_history_entry_and_oversized_documentation(gemini, history_id: int) -> None:
    client, models = gemini
    assert generate(client, 999_999_999).json()["error"]["code"] == "request_not_found"
    assert generate(client, history_id, documentation="x" * 20_001).status_code == 422
    assert models.calls == []


def test_proposed_requests_are_rebuilt_on_the_original_host_and_shown_for_review(gemini, history_id: int) -> None:
    client, _ = gemini
    out = generate(client, history_id).json()
    new_request = out["created"][2]["test"]
    assert new_request["request"]["url"] == "https://api.example.com/users/999999?verbose=1"
    assert new_request["review"] == {
        "method": "GET", "full_url": "https://api.example.com/users/999999?verbose=1", "headers": [], "body": None,
        "writes_data": False,
        "auth": "Credentials are not part of the test: you give them when running, and they are never stored.",
    }
    assert any("original request's host" in note for note in out["notes"])
    assert out["created"][0]["test"]["review"] is None


@pytest.mark.parametrize(("proposed", "expected"), [
    ("/users/5", "https://api.example.com/users/5"),
    ("users/5?x=1", "https://api.example.com/users/5?x=1"),
    ("http://evil.example.net/steal", "https://api.example.com/steal"),
    ("//evil.example.net/steal", "https://api.example.com/steal"),
    ("http://169.254.169.254/latest/meta-data", "https://api.example.com/latest/meta-data"),
    ("http://<ip>:8001/users/5", "https://api.example.com/users/5"),
    ("/users/{id}", None),
    ("/users/%7Bid%7D", None),
    ("/users?token=[REDACTED]", None),
])
def test_rebuild_on_original_host(proposed: str, expected: str | None) -> None:
    assert rebuild_on_original_host(proposed, "https://user:pw@api.example.com/users/1?key=x") == expected


def test_asking_again_does_not_create_duplicates(gemini, history_id: int) -> None:
    client, models = gemini
    first = generate(client, history_id).json()
    second = generate(client, history_id).json()
    assert len(first["created"]) == 3 and second["created"] == [] and second["duplicates"] == 3
    assert len(models.calls) == 1


def test_ai_write_requests_need_an_extra_confirmation_to_approve(db: Session, history_id: int) -> None:  # noqa: F811
    proposal = {"tests": [{"name": "Create with missing fields", "category": "negative", "execution_mode": "sends_new_request",
                           "assertions": [{"type": "status_code", "expected": 422}],
                           "request": {"method": "POST", "url": "/users", "body": "{\"role\": \"member\"}"}}]}
    for client in make_client(db, gemini_with(FakeModels(json.dumps(proposal)))):
        test = generate(client, history_id).json()["created"][0]["test"]
        assert test["review"]["writes_data"] is True and test["review"]["method"] == "POST"
        assert test["review"]["body"] == "{\"role\": \"member\"}"

        refused = client.post(f"/api/v1/tests/{test['id']}/approve")
        assert refused.status_code == 400 and refused.json()["error"]["code"] == "write_confirmation_required"
        refused = client.post(f"/api/v1/tests/{test['id']}/approve", json={"confirm_write": False})
        assert refused.status_code == 400

        approved = client.post(f"/api/v1/tests/{test['id']}/approve", json={"confirm_write": True})
        assert approved.status_code == 200 and approved.json()["status"] == "approved"


def test_pending_ai_tests_cannot_run_and_edits_need_a_new_approval(gemini, history_id: int) -> None:
    client, _ = gemini
    test = generate(client, history_id).json()["created"][2]["test"]
    blocked = client.post("/api/v1/tests/run", json={"test_ids": [test["id"]]})
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "test_not_approved"

    assert client.post(f"/api/v1/tests/{test['id']}/approve").json()["status"] == "approved"
    edited = client.patch(f"/api/v1/tests/{test['id']}", json={"request": {"method": "GET", "url": "https://api.example.com/users/0"}})
    assert edited.json()["status"] == "pending"
    assert edited.json()["review"]["full_url"] == "https://api.example.com/users/0"


@pytest.mark.parametrize(("kind", "body"), [
    ("text", "Hello alex.real@example.com, your token is resp-SECRET-token-123"),
    ("json", '{"email": "alex.real@example.com", "token": "resp-SECRET-token-123", "items": [1, 2'),
])
def test_text_and_cut_off_bodies_are_sanitised_too(db: Session, kind: str, body: str) -> None:  # noqa: F811
    row = ApiRequest(method=HttpMethod.GET, url="https://api.example.com/users/1")
    row.response = ApiResponse(status_code=200, headers=[["content-type", "text/plain"]], body=body, body_kind=kind, time_ms=10)
    db.add(row)
    db.commit()
    models = FakeModels(json.dumps(GOOD))
    for client in make_client(db, gemini_with(models)):
        assert generate(client, row.id).status_code == 201
    prompt = models.calls[0]["contents"]
    assert "alex.real@example.com" not in prompt and SECRET_TOKEN not in prompt
