from collections.abc import Callable

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.db import get_engine, make_engine
from app.errors import AppError
from tests.conftest import FRONTEND


def assert_error(response, status: int, code: str) -> dict:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]
    return body["error"]


def test_health_returns_ok_with_version_environment_and_database(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "0.1.0", "environment": "test", "database": "ok"}


def test_health_reports_an_unreachable_database_without_details(app: FastAPI, client: TestClient) -> None:
    app.dependency_overrides[get_engine] = lambda: make_engine("mysql+pymysql://user:secret-pw@127.0.0.1:1/none")
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["database"] == "unavailable"
    assert "secret-pw" not in response.text and "127.0.0.1" not in response.text


def test_health_uses_the_apps_own_settings(client_for: Callable[..., TestClient]) -> None:
    assert client_for(app_env="development").get("/api/v1/health").json()["environment"] == "development"


def test_health_is_only_under_the_versioned_prefix(client: TestClient) -> None:
    assert_error(client.get("/health"), 404, "not_found")


def test_unknown_route_returns_404_in_the_standard_format(client: TestClient) -> None:
    error = assert_error(client.get("/api/v1/does-not-exist"), 404, "not_found")
    assert error["message"] == "Not Found"


def test_wrong_method_returns_405_in_the_standard_format(client: TestClient) -> None:
    response = client.post("/api/v1/health")
    assert_error(response, 405, "method_not_allowed")
    assert response.headers["allow"] == "GET"


class Credentials(BaseModel):
    username: str = Field(min_length=3)
    port: int


def add_test_routes(app: FastAPI) -> None:
    @app.post("/api/v1/_test/validate")
    def validate(body: Credentials) -> dict[str, str]:
        return {"ok": "yes"}

    @app.get("/api/v1/_test/app-error")
    def app_error() -> None:
        raise AppError(409, "duplicate_test", "A test with this name already exists.")

    @app.get("/api/v1/_test/crash")
    def crash() -> None:
        raise RuntimeError("database password is hunter2")


def test_validation_errors_name_the_fields_but_never_echo_the_input(app: FastAPI, client: TestClient) -> None:
    add_test_routes(app)
    response = client.post("/api/v1/_test/validate", json={"username": "x", "port": "secret-token-abc"})
    error = assert_error(response, 422, "validation_error")
    assert "username" in error["message"]
    assert "port" in error["message"]
    assert "secret-token-abc" not in response.text


def test_invalid_json_body_is_a_validation_error(app: FastAPI, client: TestClient) -> None:
    add_test_routes(app)
    response = client.post("/api/v1/_test/validate", content=b"{not json", headers={"Content-Type": "application/json"})
    assert_error(response, 422, "validation_error")


def test_app_errors_keep_their_status_code_and_message(app: FastAPI, client: TestClient) -> None:
    add_test_routes(app)
    error = assert_error(client.get("/api/v1/_test/app-error"), 409, "duplicate_test")
    assert error["message"] == "A test with this name already exists."


def test_unexpected_errors_return_a_generic_500_without_details(app: FastAPI, client: TestClient, caplog) -> None:
    add_test_routes(app)
    response = client.get("/api/v1/_test/crash")
    error = assert_error(response, 500, "internal_error")
    assert error["message"] == "Something went wrong on the server."
    assert "hunter2" not in response.text
    assert "Traceback" not in response.text
    assert any("RuntimeError" in record.getMessage() for record in caplog.records)


def test_cors_allows_the_local_frontend(client: TestClient) -> None:
    response = client.options("/api/v1/health", headers={"Origin": FRONTEND, "Access-Control-Request-Method": "GET"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONTEND
    assert "access-control-allow-credentials" not in response.headers


def test_cors_rejects_other_origins(client: TestClient) -> None:
    preflight = client.options("/api/v1/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in preflight.headers
    simple = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in simple.headers


def test_cors_origin_has_no_trailing_slash_even_if_configured_with_one(client_for: Callable[..., TestClient]) -> None:
    client = client_for(frontend_origin=FRONTEND + "/")
    response = client.get("/api/v1/health", headers={"Origin": FRONTEND})
    assert response.headers["access-control-allow-origin"] == FRONTEND


def test_swagger_and_openapi_are_available_outside_production(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json").json()
    assert "/api/v1/health" in schema["paths"]
    assert schema["info"]["title"] == "TestPilot AI API"


def test_swagger_is_disabled_in_production(client_for: Callable[..., TestClient]) -> None:
    client = client_for(app_env="production")
    assert_error(client.get("/docs"), 404, "not_found")
    assert_error(client.get("/openapi.json"), 404, "not_found")
    assert client.get("/api/v1/health").status_code == 200
