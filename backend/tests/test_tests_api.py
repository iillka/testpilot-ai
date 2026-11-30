import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ApiRequest, ApiResponse, TestCase, TestResult
from app.models.enums import HttpMethod, TestSource, TestStatus
from app.routers.requests import get_request_executor
from app.services.request_executor import RequestExecutor
from tests.conftest import build_app, make_settings
from tests.fakes import PUBLIC_V4, Recorder, fake_resolver
from tests.test_history import db, engine  # noqa: F401  (shared MySQL test-database fixtures)

BODY = {"id": 1, "email": "alex@example.com", "role": "admin", "token": "resp-SECRET-token"}


def api(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/slow-error":
        return httpx.Response(500, json={"error": "boom"})
    return httpx.Response(200 if request.method == "GET" else 201, json=BODY, headers={"Content-Type": "application/json"})


@pytest.fixture
def setup(db: Session) -> Iterator[tuple[TestClient, Recorder, Session]]:  # noqa: F811
    settings = make_settings(app_env="test", max_tests_per_run=5)
    app = build_app(settings)
    recorder = Recorder(api)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_request_executor] = lambda: RequestExecutor(
        settings, transport=recorder.transport, resolver=fake_resolver({"api.example.com": [PUBLIC_V4]}))
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, recorder, db


@pytest.fixture
def history_id(db: Session) -> int:  # noqa: F811
    row = ApiRequest(method=HttpMethod.GET, url="https://api.example.com/users/1")
    row.response = ApiResponse(status_code=200, headers=[["content-type", "application/json"]], body=json.dumps(BODY),
                               body_kind="json", size_bytes=60, time_ms=120)
    db.add(row)
    db.commit()
    return row.id


RULES = [{"type": "status_code", "expected": 200}, {"type": "field_value", "path": "$.role", "expected": "admin"}]


def create(client: TestClient, request_id: int, **fields: object) -> dict:
    payload = {"request_id": request_id, "name": "Returns the user", "assertions": RULES} | fields
    response = client.post("/api/v1/tests", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_manual_tests_are_approved_and_show_readable_rules(setup, history_id: int) -> None:
    client, _, _ = setup
    test = create(client, history_id, category="normal")
    assert test["source"] == "manual" and test["status"] == "approved" and test["is_mock"] is False
    assert test["rules"] == ["status == 200", '$.role == "admin"']
    assert test["created_at"].endswith("Z")
    assert client.get(f"/api/v1/tests/{test['id']}").json()["name"] == "Returns the user"
    assert [t["id"] for t in client.get("/api/v1/tests", params={"request_id": history_id}).json()] == [test["id"]]


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"assertions": []}, 422),
        ({"assertions": [{"type": "status_code", "expected": 200}] * 21}, 422),
        ({"assertions": [{"type": "python", "code": "import os"}]}, 422),
        ({"name": "   "}, 422),
        ({"execution_mode": "sends_new_request"}, 422),
        ({"request": {"method": "GET", "url": "https://api.example.com/x"}}, 422),
    ],
)
def test_invalid_tests_are_rejected(setup, history_id: int, payload: dict, status: int) -> None:
    client, _, _ = setup
    response = client.post("/api/v1/tests", json={"request_id": history_id, "name": "x", "assertions": RULES} | payload)
    assert response.status_code == status
    assert response.json()["error"]["code"] == "validation_error"


def test_a_test_needs_an_existing_history_entry(setup) -> None:
    client, _, _ = setup
    response = client.post("/api/v1/tests", json={"request_id": 999_999_999, "name": "x", "assertions": RULES})
    assert response.status_code == 404 and response.json()["error"]["code"] == "request_not_found"


@pytest.mark.parametrize(
    "request_part",
    [
        {"headers": [{"key": "Authorization", "value": "Bearer abc"}]},
        {"headers": [{"key": "X-Api-Key", "value": "k"}]},
        {"query_params": [{"key": "access_token", "value": "t"}]},
        {"body": json.dumps({"username": "a", "password": "secret"}), "method": "POST"},
    ],
)
def test_tests_that_send_requests_cannot_contain_credentials(setup, history_id: int, request_part: dict) -> None:
    client, _, _ = setup
    request = {"method": "GET", "url": "https://api.example.com/users/1"} | request_part
    response = client.post("/api/v1/tests", json={"request_id": history_id, "name": "x", "assertions": RULES,
                                                  "execution_mode": "sends_new_request", "request": request})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "secret_in_test"


def test_edit_and_delete(setup, history_id: int) -> None:
    client, _, db = setup  # noqa: F811
    test = create(client, history_id)
    edited = client.patch(f"/api/v1/tests/{test['id']}", json={"name": "Renamed", "assertions": [{"type": "status_code", "expected": 404}]}).json()
    assert edited["name"] == "Renamed" and edited["rules"] == ["status == 404"]
    assert edited["status"] == "approved"
    assert client.delete(f"/api/v1/tests/{test['id']}").status_code == 204
    assert client.get(f"/api/v1/tests/{test['id']}").status_code == 404


def test_editing_an_ai_test_sends_it_back_to_pending(setup, history_id: int) -> None:
    client, _, db = setup  # noqa: F811
    ai = TestCase(request_id=history_id, name="AI test", source=TestSource.AI, status=TestStatus.APPROVED, assertions=RULES)
    db.add(ai)
    db.commit()
    renamed = client.patch(f"/api/v1/tests/{ai.id}", json={"name": "Better name"}).json()
    assert renamed["status"] == "approved"
    changed = client.patch(f"/api/v1/tests/{ai.id}", json={"assertions": [{"type": "status_code", "expected": 201}]}).json()
    assert changed["status"] == "pending"
    assert client.post(f"/api/v1/tests/{ai.id}/approve").json()["status"] == "approved"
    assert client.post(f"/api/v1/tests/{ai.id}/reject").json()["status"] == "rejected"
    assert [t["id"] for t in client.get("/api/v1/tests", params={"status": "rejected"}).json()] == [ai.id]


def test_unknown_test_ids_are_404(setup) -> None:
    client, _, _ = setup
    for method, path in [("get", "/api/v1/tests/999999999"), ("patch", "/api/v1/tests/999999999"), ("delete", "/api/v1/tests/999999999"),
                         ("post", "/api/v1/tests/999999999/approve"), ("get", "/api/v1/runs/999999999")]:
        response = client.request(method.upper(), path, json={} if method == "patch" else None)
        assert response.status_code == 404, (method, path)


def test_run_checks_the_saved_response_without_any_network_call(setup, history_id: int) -> None:
    client, recorder, db = setup  # noqa: F811
    passing = create(client, history_id)
    failing = create(client, history_id, name="Expects 404", assertions=[{"type": "status_code", "expected": 404}])
    run = client.post("/api/v1/tests/run", json={"test_ids": [passing["id"], failing["id"]]}).json()
    assert recorder.requests == []
    assert (run["total"], run["passed"], run["failed"]) == (2, 1, 1)
    first, second = run["results"]
    assert first["passed"] is True and first["error_message"] is None and first["time_ms"] == 120
    assert second["assertions"] == [{"rule": "status == 404", "passed": False, "actual": "status 200", "message": "Expected status == 404, got 200."}]
    assert second["error_message"] == "Expected status == 404, got 200."
    assert client.get(f"/api/v1/runs/{run['id']}").json() == run


def test_run_with_a_new_request_uses_the_safe_executor_and_saves_history(setup, history_id: int) -> None:
    client, recorder, db = setup  # noqa: F811
    test = create(client, history_id, execution_mode="sends_new_request",
                  request={"method": "GET", "url": "https://api.example.com/users/1", "headers": [{"key": "Accept", "value": "application/json"}]},
                  assertions=[{"type": "status_code", "expected": 200}, {"type": "header", "name": "content-type", "operator": "contains", "expected": "json"}])
    before = db.query(ApiRequest).count()
    run = client.post("/api/v1/tests/run", json={"test_ids": [test["id"]], "auth": {"type": "bearer", "token": "run-only-SECRET"}}).json()
    assert run["passed"] == 1
    sent = recorder.requests[0]
    assert sent.url.host == PUBLIC_V4
    assert sent.headers["authorization"] == "Bearer run-only-SECRET"
    db.expire_all()
    assert db.query(ApiRequest).count() == before + 1
    stored = json.dumps([r.headers for r in db.query(ApiRequest).all()]) + json.dumps(db.get(TestCase, test["id"]).request_override)
    assert "run-only-SECRET" not in stored


def test_only_approved_tests_run(setup, history_id: int) -> None:
    client, recorder, db = setup  # noqa: F811
    pending = TestCase(request_id=history_id, name="AI draft", source=TestSource.AI, assertions=RULES)
    db.add(pending)
    db.commit()
    approved = create(client, history_id)
    response = client.post("/api/v1/tests/run", json={"test_ids": [approved["id"], pending.id]})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "test_not_approved"
    assert str(pending.id) in response.json()["error"]["message"]
    assert db.query(TestResult).count() == 0


def test_write_requests_need_confirmation(setup, history_id: int) -> None:
    client, recorder, _ = setup
    test = create(client, history_id, execution_mode="sends_new_request", assertions=[{"type": "status_code", "expected": 201}],
                  request={"method": "POST", "url": "https://api.example.com/users", "body": '{"name": "Test User"}'})
    refused = client.post("/api/v1/tests/run", json={"test_ids": [test["id"]]})
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "write_confirmation_required"
    assert recorder.requests == []
    run = client.post("/api/v1/tests/run", json={"test_ids": [test["id"]], "confirm_writes": True}).json()
    assert run["passed"] == 1 and recorder.requests[0].method == "POST"


def test_run_limits_and_unknown_ids(setup, history_id: int) -> None:
    client, _, _ = setup
    ids = [create(client, history_id, name=f"t{i}")["id"] for i in range(6)]
    too_many = client.post("/api/v1/tests/run", json={"test_ids": ids})
    assert too_many.status_code == 400 and too_many.json()["error"]["code"] == "too_many_tests"
    duplicates = client.post("/api/v1/tests/run", json={"test_ids": [ids[0]] * 10}).json()
    assert duplicates["total"] == 1
    missing = client.post("/api/v1/tests/run", json={"test_ids": [ids[0], 999_999_999]})
    assert missing.status_code == 404 and "999999999" in missing.json()["error"]["message"]
    assert client.post("/api/v1/tests/run", json={"test_ids": []}).status_code == 422


def test_a_blocked_request_fails_the_test_instead_of_crashing_the_run(setup, history_id: int, db: Session) -> None:  # noqa: F811
    client, recorder, _ = setup
    case = TestCase(request_id=history_id, name="Internal", source=TestSource.MANUAL, status=TestStatus.APPROVED,
                    execution_mode="sends_new_request", request_override={"method": "GET", "url": "http://10.0.0.5/admin"},
                    assertions=[{"type": "status_code", "expected": 200}])
    db.add(case)
    db.commit()
    run = client.post("/api/v1/tests/run", json={"test_ids": [case.id]}).json()
    assert run["failed"] == 1
    assert run["results"][0]["assertions"][0]["actual"] == "no response (url_blocked)"
    assert recorder.requests == []


def test_actual_values_are_redacted_before_results_are_stored(setup, history_id: int, db: Session) -> None:  # noqa: F811
    client, _, _ = setup
    test = create(client, history_id, execution_mode="sends_new_request", request={"method": "GET", "url": "https://api.example.com/u"},
                  assertions=[{"type": "field_value", "path": "$.email", "expected": "x"},
                              {"type": "field_value", "path": "$.note", "operator": "contains", "expected": "y"}])
    client.post("/api/v1/tests/run", json={"test_ids": [test["id"]]})
    db.expire_all()
    result = db.query(TestResult).one()
    assert result.passed is False
    assert result.actual[0]["actual"] == '"alex@example.com"'
    assert result.expected == ['$.email == "x"', '$.note contains "y"']


def test_rules_that_read_secret_fields_never_store_the_secret(setup, history_id: int, db: Session) -> None:  # noqa: F811
    client, _, _ = setup
    test = create(client, history_id, execution_mode="sends_new_request", request={"method": "GET", "url": "https://api.example.com/u"},
                  assertions=[{"type": "field_value", "path": "$.token", "expected": "something-else"},
                              {"type": "required_field", "path": "$.token"},
                              {"type": "field_type", "path": "$.token", "expected": "integer"},
                              {"type": "header", "name": "Content-Type", "operator": "equals", "expected": "text/plain"}])
    run = client.post("/api/v1/tests/run", json={"test_ids": [test["id"]]}).json()
    stored = json.dumps(run) + json.dumps([r.actual for r in db.query(TestResult).all()]) + str(db.query(TestResult).one().error_message)
    assert "resp-SECRET-token" not in stored
    first = run["results"][0]["assertions"][0]
    assert first["actual"] == "[REDACTED]" and first["message"] == 'Expected $.token == "something-else", got [REDACTED].'
    assert run["results"][0]["assertions"][2]["actual"] == "[REDACTED]"
    assert run["results"][0]["assertions"][3]["actual"] == '"application/json"'


def test_deleting_the_history_entry_deletes_its_tests_and_results(setup, history_id: int, db: Session) -> None:  # noqa: F811
    client, _, _ = setup
    test = create(client, history_id)
    client.post("/api/v1/tests/run", json={"test_ids": [test["id"]]})
    assert client.delete(f"/api/v1/requests/{history_id}").status_code == 204
    db.expire_all()
    assert db.query(TestCase).count() == 0 and db.query(TestResult).count() == 0


def test_review_shows_the_full_url_with_query_parameters(setup, history_id: int) -> None:
    client, _, _ = setup
    test = create(client, history_id, execution_mode="sends_new_request", request={
        "method": "GET", "url": "https://api.example.com/users?fields=id",
        "query_params": [{"key": "page", "value": "2"}, {"key": "debug", "value": "1", "enabled": False}, {"key": "", "value": "x"}],
    })
    assert test["review"]["full_url"] == "https://api.example.com/users?fields=id&page=2"


def test_edits_keep_mode_and_request_consistent(setup, history_id: int) -> None:
    client, _, _ = setup
    saved = create(client, history_id)
    patch = lambda body: client.patch(f"/api/v1/tests/{saved['id']}", json=body)  # noqa: E731
    response = patch({"execution_mode": "sends_new_request"})
    assert response.status_code == 422 and "needs a request" in response.json()["error"]["message"]
    response = patch({"request": {"method": "GET", "url": "https://api.example.com/users/2"}})
    assert response.status_code == 422 and "has no request" in response.json()["error"]["message"]
    both = patch({"execution_mode": "sends_new_request", "request": {"method": "GET", "url": "https://api.example.com/users/2"}})
    assert both.status_code == 200 and both.json()["review"]["full_url"] == "https://api.example.com/users/2"
    assert patch({"request": None}).status_code == 422
    back = patch({"execution_mode": "validates_existing_response", "request": None})
    assert back.status_code == 200 and back.json()["request"] is None and back.json()["review"] is None


def test_a_refused_edit_changes_nothing(setup, history_id: int) -> None:
    client, _, db = setup
    test = create(client, history_id, execution_mode="sends_new_request",
                  request={"method": "GET", "url": "https://api.example.com/users/2"})
    refused = client.patch(f"/api/v1/tests/{test['id']}", json={
        "name": "Renamed", "request": {"method": "GET", "url": "https://api.example.com/users/2", "headers": [{"key": "Authorization", "value": "Bearer x"}]}})
    assert refused.status_code == 400
    db.commit()
    assert client.get(f"/api/v1/tests/{test['id']}").json()["name"] == test["name"]


def test_the_latest_result_comes_with_the_test_until_it_is_edited(setup, history_id: int) -> None:
    client, _, _ = setup
    test = create(client, history_id)
    assert client.get(f"/api/v1/tests/{test['id']}").json()["last_result"] is None
    run = client.post("/api/v1/tests/run", json={"test_ids": [test["id"]]}).json()
    listed = client.get("/api/v1/tests", params={"request_id": history_id}).json()[0]
    assert listed["last_result"]["id"] == run["results"][0]["id"] and listed["last_result"]["passed"] is True
    assert listed["last_result"]["assertions"][0]["rule"] == "status == 200"
    client.patch(f"/api/v1/tests/{test['id']}", json={"assertions": [{"type": "status_code", "expected": 404}]})
    assert client.get(f"/api/v1/tests/{test['id']}").json()["last_result"] is None
    second = client.post("/api/v1/tests/run", json={"test_ids": [test["id"]]}).json()
    assert client.get(f"/api/v1/tests/{test['id']}").json()["last_result"]["id"] == second["results"][0]["id"]


def test_listing_many_tests_does_not_query_once_per_test(setup, history_id: int, db: Session) -> None:  # noqa: F811
    from sqlalchemy import event

    client, _, _ = setup
    ids = [create(client, history_id, name=f"Test {i}")["id"] for i in range(5)]
    assert client.post("/api/v1/tests/run", json={"test_ids": ids}).status_code == 200
    statements: list[str] = []
    listener = lambda *args: statements.append(args[2])  # noqa: E731  (conn, cursor, statement, …)
    event.listen(db.get_bind(), "before_cursor_execute", listener)
    try:
        listed = client.get("/api/v1/tests", params={"request_id": history_id}).json()
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", listener)
    assert len(listed) == 5 and all(t["last_result"] for t in listed)
    assert len([s for s in statements if s.lstrip().upper().startswith("SELECT")]) <= 4
