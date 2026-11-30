from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ApiRequest, TestCase
from app.models.enums import HttpMethod, TestSource, TestStatus
from tests.conftest import FRONTEND, build_app, make_settings
from tests.test_history import db, engine  # noqa: F401  (shared MySQL test-database fixtures)

EVIL = "https://evil.example"


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:  # noqa: F811
    app = build_app(make_settings())
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def pending_test(db: Session) -> int:  # noqa: F811
    row = ApiRequest(method=HttpMethod.GET, url="https://api.example.com/users/1")
    db.add(row)
    db.flush()
    case = TestCase(request_id=row.id, name="AI proposal", source=TestSource.AI, status=TestStatus.PENDING,
                    assertions=[{"type": "status_code", "expected": 200}])
    db.add(case)
    db.commit()
    return case.id


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "127.0.0.1.evil.example", "attacker.localhost.evil"])
def test_requests_for_other_host_names_are_refused(client: TestClient, host: str) -> None:
    response = client.get("/api/v1/health", headers={"Host": host})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_host"


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:8000", "127.0.0.1", "[::1]:8000"])
def test_local_host_names_work(client: TestClient, host: str) -> None:
    assert client.get("/api/v1/health", headers={"Host": host}).status_code == 200


def test_a_website_cannot_approve_a_test_behind_your_back(client: TestClient, db: Session, pending_test: int) -> None:  # noqa: F811
    response = client.post(f"/api/v1/tests/{pending_test}/approve", headers={"Origin": EVIL})
    assert response.status_code == 403 and response.json()["error"]["code"] == "cross_site_request"
    db.expire_all()
    assert db.get(TestCase, pending_test).status == TestStatus.PENDING


@pytest.mark.parametrize(("method", "path"), [
    ("POST", "/api/v1/tests/1/reject"), ("POST", "/api/v1/results/1/analyze"), ("DELETE", "/api/v1/requests/1"),
    ("PUT", "/api/v1/settings"), ("PATCH", "/api/v1/tests/1"), ("POST", "/api/v1/tests/run"),
])
def test_every_change_from_another_website_is_refused(client: TestClient, method: str, path: str) -> None:
    response = client.request(method, path, headers={"Origin": EVIL})
    assert response.status_code == 403 and response.json()["error"]["code"] == "cross_site_request"


@pytest.mark.parametrize("origin", [FRONTEND, "http://127.0.0.1:8000", "http://localhost:8000"])
def test_the_app_swagger_and_tools_without_origin_still_work(client: TestClient, pending_test: int, origin: str) -> None:
    assert client.post(f"/api/v1/tests/{pending_test}/approve", headers={"Origin": origin, "Host": "127.0.0.1:8000"}).status_code == 200
    assert client.post(f"/api/v1/tests/{pending_test}/reject").status_code == 200


def test_reading_is_not_affected_by_origin(client: TestClient) -> None:
    assert client.get("/api/v1/health", headers={"Origin": EVIL}).status_code == 200
