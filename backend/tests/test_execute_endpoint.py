from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from app.routers.requests import get_request_executor
from app.services.request_executor import RequestExecutor
from tests.conftest import LOCAL_API, build_app, make_settings
from tests.fakes import PUBLIC_V4, Recorder, fake_resolver

URL = "/api/v1/requests/execute"
DNS = fake_resolver({"api.example.com": [PUBLIC_V4]})


def client_with(handler: Callable[[httpx.Request], object], **settings: object) -> tuple[TestClient, Recorder]:
    values: dict[str, object] = {"app_env": "test"} | settings
    app_settings = make_settings(**values)
    app = build_app(app_settings)
    recorder = Recorder(handler)
    app.dependency_overrides[get_request_executor] = lambda: RequestExecutor(app_settings, transport=recorder.transport, resolver=DNS)
    return TestClient(app, base_url=LOCAL_API, raise_server_exceptions=False), recorder


def ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"hello": "world"})


def test_executes_and_returns_the_response() -> None:
    client, rec = client_with(ok)
    response = client.post(URL, json={"method": "GET", "url": "https://api.example.com/x"})
    assert response.status_code == 200
    body = response.json()
    assert body["error"] is None
    assert body["response"]["status"] == 200
    assert body["response"]["body_json"] == {"hello": "world"}
    assert body["final_url"] == "https://api.example.com/x"
    assert len(rec.requests) == 1


def test_failures_after_sending_are_200_with_an_error() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    client, _ = client_with(refuse)
    body = client.post(URL, json={"method": "GET", "url": "https://api.example.com/x"}).json()
    assert body["response"] is None
    assert body["error"]["code"] == "connection_failed"


def test_blocked_url_is_400_in_the_standard_format() -> None:
    client, rec = client_with(ok)
    response = client.post(URL, json={"method": "GET", "url": "http://192.168.1.1/admin"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "url_blocked"
    assert rec.requests == []


def test_unconfirmed_write_is_400() -> None:
    client, rec = client_with(ok)
    response = client.post(URL, json={"method": "DELETE", "url": "https://api.example.com/users/1"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "write_confirmation_required"
    assert rec.requests == []


@pytest.mark.parametrize(
    "payload",
    [
        {"method": "TRACE", "url": "https://api.example.com/"},
        {"method": "GET"},
        {"method": "GET", "url": ""},
        {"method": "GET", "url": "https://api.example.com/", "headers": [{"key": "Host", "value": "evil.example"}]},
        {"method": "GET", "url": "https://api.example.com/", "headers": [{"key": "Transfer-Encoding", "value": "chunked"}]},
        {"method": "GET", "url": "https://api.example.com/", "headers": [{"key": "X-A", "value": "a\r\nX-Injected: 1"}]},
        {"method": "GET", "url": "https://api.example.com/", "headers": [{"key": "Bad Name", "value": "x"}]},
        {"method": "GET", "url": "https://api.example.com/", "auth": {"type": "bearer", "token": ""}},
        {"method": "GET", "url": "https://api.example.com/", "auth": {"type": "oauth2"}},
        {"method": "GET", "url": "https://api.example.com/" + "a" * 2100},
    ],
)
def test_invalid_input_is_422(payload: dict) -> None:
    client, rec = client_with(ok)
    response = client.post(URL, json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert rec.requests == []


def test_secrets_are_never_echoed_in_validation_errors() -> None:
    client, _ = client_with(ok)
    response = client.post(URL, json={"method": "GET", "url": "https://api.example.com/",
                                      "auth": {"type": "basic", "username": ["not-a-string"], "password": "hunter2-secret"}})
    assert response.status_code == 422
    assert "hunter2-secret" not in response.text


def test_rate_limit_returns_429_after_the_limit() -> None:
    client, rec = client_with(ok, rate_limit_per_minute=3)
    codes = [client.post(URL, json={"method": "GET", "url": "https://api.example.com/"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert len(rec.requests) == 3
    assert client.post(URL, json={"method": "GET", "url": "https://api.example.com/"}).json()["error"]["code"] == "rate_limited"


def test_mock_api_is_reachable_in_development_only() -> None:
    dev, rec = client_with(ok, app_env="development", mock_api_url="http://127.0.0.1:8001")
    assert dev.post(URL, json={"method": "GET", "url": "http://127.0.0.1:8001/ok"}).status_code == 200
    assert str(rec.requests[0].url) == "http://127.0.0.1:8001/ok"
    test_env, _ = client_with(ok, app_env="test")
    assert test_env.post(URL, json={"method": "GET", "url": "http://127.0.0.1:8001/ok"}).status_code == 400


def test_endpoint_is_documented_in_swagger() -> None:
    client, _ = client_with(ok)
    paths = client.get("/openapi.json").json()["paths"]
    assert "post" in paths[URL]
