import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import database_url, get_db, make_engine
from app.models import ApiRequest, ApiResponse, TestCase
from app.models.enums import HttpMethod, TestSource
from app.routers.requests import get_request_executor
from app.services import history
from app.services.request_executor import RequestExecutor
from tests.conftest import build_app, make_settings
from tests.fakes import PUBLIC_V4, Recorder, fake_resolver
from tests.test_database import alembic_config

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
SECRETS = ["tok-bearer-SECRET-1", "key-api-SECRET-2", "cookie-SECRET-3", "param-SECRET-4", "body-pass-SECRET-5",
           "resp-cookie-SECRET-6", "resp-token-SECRET-7", JWT, "url-SECRET-8", "basic-SECRET-9"]


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    test_engine = make_engine(database_url(get_settings(), test=True))
    try:
        with test_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        pytest.skip("MySQL test database not reachable. Start it with `docker compose up -d`.")
    from alembic import command

    with test_engine.begin() as connection:
        command.upgrade(alembic_config(connection), "head")
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    outer = connection.begin()
    with Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
        yield session
    outer.rollback()
    connection.close()


def api_answer(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={"id": 7, "name": "Alex", "access_token": "resp-token-SECRET-7", "note": f"Bearer {JWT}"},
        headers={"Set-Cookie": "sid=resp-cookie-SECRET-6; HttpOnly", "X-Trace": "abc"},
    )


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    settings = make_settings(app_env="test")
    app = build_app(settings)
    recorder = Recorder(api_answer)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_request_executor] = lambda: RequestExecutor(
        settings, transport=recorder.transport, resolver=fake_resolver({"api.example.com": [PUBLIC_V4]}))
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def execute(client: TestClient, **fields: object) -> dict:
    payload = {"method": "GET", "url": "https://api.example.com/users/7"} | fields
    response = client.post("/api/v1/requests/execute", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def all_stored_text(db: Session) -> str:
    db.expire_all()
    parts = []
    for row in db.query(ApiRequest).all():
        parts += [row.url, json.dumps(row.query_params), json.dumps(row.headers), row.body or ""]
    for row in db.query(ApiResponse).all():
        parts += [json.dumps(row.headers), row.body or "", row.final_url or "", row.error_message or ""]
    return "\n".join(parts)


def test_secrets_never_reach_the_database(client: TestClient, db: Session) -> None:
    result = execute(
        client,
        method="POST", confirm_write=True,
        url="https://api.example.com/login?session=url-SECRET-8&page=1",
        auth={"type": "bearer", "token": "tok-bearer-SECRET-1"},
        headers=[{"key": "X-Api-Key", "value": "key-api-SECRET-2"}, {"key": "Cookie", "value": "a=cookie-SECRET-3"},
                 {"key": "Accept", "value": "application/json"}],
        query_params=[{"key": "access_token", "value": "param-SECRET-4"}, {"key": "lang", "value": "en"}],
        body=json.dumps({"user": "alex", "password": "body-pass-SECRET-5"}),
    )
    assert result["response"]["body_json"]["access_token"] == "resp-token-SECRET-7"
    assert result["history_id"] is not None
    stored = all_stored_text(db)
    for secret in SECRETS:
        assert secret not in stored, f"{secret!r} leaked into history"
    for kept in ["Accept", "application/json", "lang", "alex", "Alex", "x-trace", "page=1"]:
        assert kept in stored


def test_auth_type_is_stored_but_never_the_secret(client: TestClient, db: Session) -> None:
    result = execute(client, auth={"type": "basic", "username": "ann", "password": "basic-SECRET-9"})
    row = db.get(ApiRequest, result["history_id"])
    assert row.auth_type.value == "basic"
    assert "basic-SECRET-9" not in all_stored_text(db)


def test_failed_requests_are_saved_with_their_error(client: TestClient, db: Session) -> None:
    result = execute(client, url="https://unknown-host.example.com/")
    assert result["error"]["code"] == "dns_failed"
    detail = client.get(f"/api/v1/requests/{result['history_id']}").json()
    assert detail["response"]["status_code"] is None
    assert detail["response"]["error_code"] == "dns_failed"


def test_blocked_requests_are_not_saved(client: TestClient, db: Session) -> None:
    response = client.post("/api/v1/requests/execute", json={"method": "GET", "url": "http://10.0.0.1/"})
    assert response.status_code == 400
    assert db.query(ApiRequest).count() == 0


def test_large_bodies_are_truncated_before_saving(db: Session) -> None:
    from app.schemas.requests import ExecuteRequest, ExecuteResponse, ResponseData

    settings = make_settings(history_max_body_bytes=1000)
    req = ExecuteRequest(method="POST", url="https://api.example.com/x", body=json.dumps({"data": "x" * 5000}), confirm_write=True)
    res = ExecuteResponse(response=ResponseData(status=200, headers=[], body_kind="text", body_text="y" * 5000, size_bytes=5000),
                          time_ms=5, final_url="https://api.example.com/x")
    row_id = history.save_execution(db, req, res, settings)
    row = db.get(ApiRequest, row_id)
    assert "truncated" in row.body and len(row.body.encode()) < 1100
    assert "truncated" in row.response.body and row.response.size_bytes == 5000


def test_a_database_failure_does_not_lose_the_response(client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.exc import OperationalError as DbError

    def broken_commit() -> None:
        raise DbError("INSERT", {}, Exception("database is down"))

    monkeypatch.setattr(db, "commit", broken_commit)
    result = execute(client)
    assert result["response"]["status"] == 200
    assert result["history_id"] is None


def add_row(db: Session, method: str, url: str, status: int | None, minutes_ago: int) -> int:
    created = datetime.now(UTC).replace(tzinfo=None).replace(microsecond=0) - timedelta(minutes=minutes_ago)
    row = ApiRequest(method=HttpMethod(method), url=url, created_at=created)
    row.response = ApiResponse(status_code=status, time_ms=10, size_bytes=5, error_code=None if status else "timeout")
    db.add(row)
    db.flush()
    return row.id


@pytest.fixture
def sample(db: Session) -> dict[str, int]:
    ids = {
        "get_ok": add_row(db, "GET", "https://api.example.com/users/1", 200, 50),
        "post_created": add_row(db, "POST", "https://api.example.com/users", 201, 40),
        "get_missing": add_row(db, "GET", "https://api.example.com/users/999", 404, 30),
        "delete_error": add_row(db, "DELETE", "https://other.example.com/sessions/current", 500, 20),
        "timeout": add_row(db, "GET", "https://slow.example.com/report_100%", None, 10),
        "redirect": add_row(db, "GET", "https://api.example.com/old", 301, 5),
    }
    db.commit()
    return ids


def ids_of(client: TestClient, **params: object) -> list[int]:
    response = client.get("/api/v1/requests", params=params)
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["items"]]


def test_list_is_newest_first_with_total_and_paging(client: TestClient, sample: dict[str, int]) -> None:
    page = client.get("/api/v1/requests", params={"limit": 2, "offset": 1}).json()
    assert page["total"] == 6 and page["limit"] == 2 and page["offset"] == 1
    assert [i["id"] for i in page["items"]] == [sample["timeout"], sample["delete_error"]]
    first = client.get("/api/v1/requests").json()["items"][0]
    assert first["id"] == sample["redirect"]
    assert first["created_at"].endswith("Z")


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"method": "GET"}, ["redirect", "timeout", "get_missing", "get_ok"]),
        ({"status_class": "2xx"}, ["post_created", "get_ok"]),
        ({"status_class": "3xx"}, ["redirect"]),
        ({"status_class": "4xx"}, ["get_missing"]),
        ({"status_class": "5xx"}, ["delete_error"]),
        ({"status_class": "error"}, ["timeout"]),
        ({"q": "users"}, ["get_missing", "post_created", "get_ok"]),
        ({"q": "OTHER.example"}, ["delete_error"]),
        ({"q": "delete"}, ["delete_error"]),
        ({"q": "100%"}, ["timeout"]),
        ({"q": "users", "method": "GET", "status_class": "2xx"}, ["get_ok"]),
        ({"q": "nothing-like-this"}, []),
    ],
)
def test_filters(client: TestClient, sample: dict[str, int], params: dict, expected: list[str]) -> None:
    assert ids_of(client, **params) == [sample[name] for name in expected]


def test_date_range_filter(client: TestClient, sample: dict[str, int]) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    since = (now - timedelta(minutes=25)).isoformat() + "Z"
    until = (now - timedelta(minutes=8)).isoformat() + "Z"
    assert ids_of(client, **{"from": since, "to": until}) == [sample["timeout"], sample["delete_error"]]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"status_class": "6xx"}, {"method": "TRACE"}, {"from": "yesterday"}])
def test_invalid_filters_are_422(client: TestClient, params: dict) -> None:
    response = client.get("/api/v1/requests", params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_get_one_entry(client: TestClient) -> None:
    result = execute(client, headers=[{"key": "Accept", "value": "application/json"}])
    detail = client.get(f"/api/v1/requests/{result['history_id']}").json()
    assert detail["request"]["method"] == "GET"
    assert detail["request"]["headers"] == [["Accept", "application/json"]]
    assert detail["response"]["status_code"] == 200
    assert detail["response"]["body_kind"] == "json"
    assert json.loads(detail["response"]["body"])["name"] == "Alex"


def test_unknown_entry_is_404(client: TestClient) -> None:
    for call in (client.get, client.delete):
        response = call("/api/v1/requests/999999999")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "request_not_found"


def test_delete_one_entry_also_deletes_its_tests(client: TestClient, db: Session) -> None:
    history_id = execute(client)["history_id"]
    db.add(TestCase(request_id=history_id, name="Returns 200", source=TestSource.MANUAL))
    db.commit()
    assert client.delete(f"/api/v1/requests/{history_id}").status_code == 204
    assert client.get(f"/api/v1/requests/{history_id}").status_code == 404
    db.expire_all()
    assert db.query(TestCase).count() == 0


def test_clear_all_needs_confirmation(client: TestClient, sample: dict[str, int]) -> None:
    refused = client.delete("/api/v1/requests")
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "confirmation_required"
    assert client.get("/api/v1/requests").json()["total"] == 6
    cleared = client.delete("/api/v1/requests", params={"confirm": "true"})
    assert cleared.json() == {"deleted": 6}
    assert client.get("/api/v1/requests").json()["total"] == 0
