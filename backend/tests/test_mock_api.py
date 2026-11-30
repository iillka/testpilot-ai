import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from mock_api.main import MAX_SLOW_MS, SCENARIOS, VALID_TOKEN, create_mock_app


@pytest.fixture
def mock() -> Iterator[TestClient]:
    with TestClient(create_mock_app()) as client:
        yield client


def test_index_lists_every_scenario(mock: TestClient) -> None:
    body = mock.get("/").json()
    assert body["scenarios"] == SCENARIOS
    assert len(SCENARIOS) == 10


def test_ok(mock: TestClient) -> None:
    response = mock.get("/ok")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["content-type"] == "application/json"


def test_users_list_has_the_three_fictional_users(mock: TestClient) -> None:
    users = mock.get("/users").json()
    assert [u["id"] for u in users] == [1, 2, 3]
    assert all(u["email"].endswith("@example.com") for u in users)
    assert set(users[0]) == {"id", "name", "email", "role"}


def test_get_user_by_id(mock: TestClient) -> None:
    assert mock.get("/users/2").json() == {"id": 2, "name": "Sam Sample", "email": "sam@example.com", "role": "member"}


def test_unknown_user_is_404(mock: TestClient) -> None:
    response = mock.get("/users/999")
    assert response.status_code == 404
    assert response.json()["error"] == "not_found"


def test_non_numeric_user_id_is_422(mock: TestClient) -> None:
    assert mock.get("/users/abc").status_code == 422


def test_create_user_returns_201_and_the_user_is_listed(mock: TestClient) -> None:
    response = mock.post("/users", json={"name": "New Person", "email": "new@example.com"})
    assert response.status_code == 201
    assert response.json() == {"id": 4, "name": "New Person", "email": "new@example.com", "role": "member"}
    assert mock.get("/users/4").status_code == 200


def test_each_app_instance_starts_fresh(mock: TestClient) -> None:
    mock.post("/users", json={"name": "Temp", "email": "temp@example.com"})
    with TestClient(create_mock_app()) as fresh:
        assert len(fresh.get("/users").json()) == 3


def test_broken_json_body_is_400(mock: TestClient) -> None:
    response = mock.post("/users", content=b'{"name": "x",', headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_json"


@pytest.mark.parametrize("body", [b"[]", b'"text"', b"null", b""])
def test_body_that_is_not_an_object_is_400(mock: TestClient, body: bytes) -> None:
    response = mock.post("/users", content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 400


def test_missing_required_fields_are_422_and_named(mock: TestClient) -> None:
    response = mock.post("/users", json={"role": "admin"})
    assert response.status_code == 422
    body = response.json()
    assert body["error"] == "validation_failed"
    assert {f["field"] for f in body["fields"]} == {"name", "email"}


@pytest.mark.parametrize(
    ("payload", "bad_field"),
    [
        ({"name": "", "email": "a@example.com"}, "name"),
        ({"name": "Ok", "email": "not-an-email"}, "email"),
        ({"name": "Ok", "email": "a@example.com", "role": "owner"}, "role"),
        ({"name": 123, "email": "a@example.com"}, "name"),
    ],
)
def test_invalid_field_values_are_422(mock: TestClient, payload: dict, bad_field: str) -> None:
    response = mock.post("/users", json=payload)
    assert response.status_code == 422
    assert [f["field"] for f in response.json()["fields"]] == [bad_field]


def test_duplicate_email_is_409_case_insensitive(mock: TestClient) -> None:
    response = mock.post("/users", json={"name": "Copy", "email": "ALEX@example.com"})
    assert response.status_code == 409
    assert response.json()["error"] == "duplicate_email"


def test_wrong_types(mock: TestClient) -> None:
    body = mock.get("/wrong-types").json()
    assert isinstance(body["id"], str)
    assert isinstance(body["name"], int)
    assert body["email"] is None
    assert isinstance(body["role"], list)
    assert body["active"] == "yes"
    assert isinstance(body["created_at"], int)


def test_unexpected_values_have_correct_types(mock: TestClient) -> None:
    body = mock.get("/unexpected").json()
    assert body["id"] == -1 and body["age"] == -5
    assert body["role"] == "superuser"
    assert "@" not in body["email"]
    assert body["created_at"].startswith("2099")


def test_auth_without_token_is_401_with_challenge(mock: TestClient) -> None:
    response = mock.get("/auth/required")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("header", ["Bearer wrong", f"Basic {VALID_TOKEN}", f"Bearer {VALID_TOKEN}x", "Bearer"])
def test_auth_with_wrong_token_is_403(mock: TestClient, header: str) -> None:
    assert mock.get("/auth/required", headers={"Authorization": header}).status_code == 403


def test_auth_with_the_demo_token_is_200(mock: TestClient) -> None:
    response = mock.get("/auth/required", headers={"Authorization": f"Bearer {VALID_TOKEN}"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "access": "granted"}


def test_error_is_500(mock: TestClient) -> None:
    response = mock.get("/error")
    assert response.status_code == 500
    assert response.json()["error"] == "internal_error"


def test_slow_waits_about_the_requested_time(mock: TestClient) -> None:
    started = time.perf_counter()
    response = mock.get("/slow", params={"ms": 200})
    elapsed = time.perf_counter() - started
    assert response.json() == {"waited_ms": 200}
    assert 0.19 <= elapsed < 2


@pytest.mark.parametrize("ms", [-1, MAX_SLOW_MS + 1, "abc"])
def test_slow_rejects_out_of_range_values(mock: TestClient, ms: object) -> None:
    assert mock.get("/slow", params={"ms": ms}).status_code == 422


def test_invalid_json_claims_json_but_does_not_parse(mock: TestClient) -> None:
    response = mock.get("/invalid-json")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    with pytest.raises(ValueError):
        response.json()
