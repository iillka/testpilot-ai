import asyncio
import base64
import gzip
import json
from collections.abc import AsyncIterator

import httpx
import pytest

from app.errors import AppError
from app.schemas.requests import ExecuteRequest
from app.services.request_executor import RequestExecutor, classify_body
from tests.conftest import make_settings
from tests.fakes import PUBLIC_V4, PUBLIC_V4_B, Recorder, fake_resolver, run

DNS = fake_resolver({
    "api.example.com": [PUBLIC_V4],
    "other.example.com": [PUBLIC_V4_B],
    "internal.example.com": ["10.0.0.7"],
})


def executor(handler, **settings) -> tuple[RequestExecutor, Recorder]:
    values = {"app_env": "test", "request_timeout_seconds": 2, "max_response_bytes": 1000, "max_redirects": 3}
    values.update(settings)
    recorder = Recorder(handler)
    return RequestExecutor(make_settings(**values), transport=recorder.transport, resolver=DNS), recorder


def send(ex: RequestExecutor, **fields):
    return run(ex.execute(ExecuteRequest(**({"method": "GET", "url": "https://api.example.com/v1/users"} | fields))))


def ok_json(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"id": 1, "name": "Alex"}, headers={"X-Trace": "abc"})


def test_get_returns_status_headers_parsed_json_size_and_time() -> None:
    ex, rec = executor(ok_json)
    result = send(ex)
    assert result.error is None
    assert result.response.status == 200
    assert result.response.body_kind == "json"
    assert result.response.body_json == {"id": 1, "name": "Alex"}
    assert ("x-trace", "abc") in result.response.headers
    assert result.response.size_bytes == len(b'{"id":1,"name":"Alex"}')
    assert result.time_ms >= 0
    assert result.redirects == 0
    assert result.final_url == "https://api.example.com/v1/users"


def test_connects_to_the_checked_ip_but_keeps_host_and_tls_name() -> None:
    ex, rec = executor(ok_json)
    send(ex, url="https://api.example.com:8443/v1/users")
    sent = rec.requests[0]
    assert sent.url.host == PUBLIC_V4
    assert sent.headers["host"] == "api.example.com:8443"
    assert sent.extensions["sni_hostname"] == "api.example.com"
    assert sent.headers["user-agent"] == "TestPilot/0.1.0"


def test_plain_http_and_ip_literals_have_no_tls_name() -> None:
    ex, rec = executor(ok_json)
    send(ex, url=f"https://{PUBLIC_V4}/")
    send(ex, url="http://api.example.com/")
    assert all("sni_hostname" not in r.extensions for r in rec.requests)


def test_enabled_query_params_are_added_to_the_url() -> None:
    ex, rec = executor(ok_json)
    send(ex, url="https://api.example.com/search?a=1", query_params=[
        {"key": "q", "value": "hello world"}, {"key": "off", "value": "x", "enabled": False}, {"key": "", "value": "ignored"},
    ])
    assert rec.requests[0].url.params.multi_items() == [("a", "1"), ("q", "hello world")]


def test_user_headers_are_sent_and_disabled_ones_are_not() -> None:
    ex, rec = executor(ok_json)
    send(ex, headers=[{"key": "Accept", "value": "application/json"}, {"key": "X-Off", "value": "1", "enabled": False},
                      {"key": "User-Agent", "value": "MyAgent/2"}])
    sent = rec.requests[0].headers
    assert sent["accept"] == "application/json"
    assert "x-off" not in sent
    assert sent["user-agent"] == "MyAgent/2"


@pytest.mark.parametrize(
    ("auth", "header", "value"),
    [
        ({"type": "bearer", "token": "tok123"}, "authorization", "Bearer tok123"),
        ({"type": "bearer", "token": "tok123", "prefix": "Token"}, "authorization", "Token tok123"),
        ({"type": "bearer", "token": "tok123", "prefix": ""}, "authorization", "tok123"),
        ({"type": "api_key", "header_name": "X-Key", "value": "k-1"}, "x-key", "k-1"),
        ({"type": "basic", "username": "ann", "password": "p:w"}, "authorization", "Basic " + base64.b64encode(b"ann:p:w").decode()),
    ],
)
def test_auth_settings_become_headers(auth: dict, header: str, value: str) -> None:
    ex, rec = executor(ok_json)
    send(ex, auth=auth, headers=[{"key": "Authorization", "value": "old"}] if header == "authorization" else [])
    assert rec.requests[0].headers.get_list(header) == [value]


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_write_methods_need_confirmation(method: str) -> None:
    ex, rec = executor(ok_json)
    with pytest.raises(AppError) as err:
        send(ex, method=method)
    assert err.value.code == "write_confirmation_required"
    assert rec.requests == []


def test_confirmed_post_sends_json_with_content_type() -> None:
    ex, rec = executor(lambda r: httpx.Response(201, json=json.loads(r.content)))
    result = send(ex, method="POST", confirm_write=True, body='{"name": "New"}')
    sent = rec.requests[0]
    assert sent.method == "POST"
    assert sent.headers["content-type"] == "application/json"
    assert json.loads(sent.content) == {"name": "New"}
    assert result.response.status == 201


def test_invalid_json_body_is_refused_unless_another_type_is_chosen() -> None:
    ex, rec = executor(ok_json)
    with pytest.raises(AppError) as err:
        send(ex, method="POST", confirm_write=True, body="{not json")
    assert err.value.code == "invalid_json_body"
    send(ex, method="POST", confirm_write=True, body="a=1&b=2", headers=[{"key": "Content-Type", "value": "application/x-www-form-urlencoded"}])
    assert rec.requests[0].content == b"a=1&b=2"
    assert rec.requests[0].headers["content-type"] == "application/x-www-form-urlencoded"


def test_too_large_request_body_is_refused() -> None:
    ex, rec = executor(ok_json, max_request_body_bytes=10)
    with pytest.raises(AppError) as err:
        send(ex, method="POST", confirm_write=True, body='{"long": "xxxxxxxxxxxx"}')
    assert err.value.status_code == 413
    assert rec.requests == []


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000/", "http://internal.example.com/", "file:///etc/passwd", "https://u:p@api.example.com/"])
def test_blocked_urls_raise_and_send_nothing(url: str) -> None:
    ex, rec = executor(ok_json)
    with pytest.raises(AppError) as err:
        send(ex, url=url)
    assert err.value.code == "url_blocked"
    assert rec.requests == []


def test_unknown_host_is_returned_as_a_dns_error() -> None:
    ex, rec = executor(ok_json)
    result = send(ex, url="https://nope.example.com/")
    assert result.response is None
    assert result.error.code == "dns_failed"


@pytest.mark.parametrize(
    ("exception", "code"),
    [
        (httpx.ConnectError("Connection refused"), "connection_failed"),
        (httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"), "tls_failed"),
        (httpx.ReadTimeout("timed out"), "timeout"),
        (httpx.RemoteProtocolError("peer closed connection"), "request_failed"),
    ],
)
def test_network_failures_become_error_results(exception: Exception, code: str) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise exception

    ex, _ = executor(fail)
    result = send(ex)
    assert result.response is None
    assert result.error.code == code
    assert "Traceback" not in result.error.message


def test_overall_timeout_stops_a_slow_server() -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200)

    ex, _ = executor(slow, request_timeout_seconds=0.2)
    result = send(ex)
    assert result.error.code == "timeout"
    assert result.time_ms < 2000


def test_declared_oversized_response_is_refused() -> None:
    ex, _ = executor(lambda r: httpx.Response(200, content=b"x" * 2000))
    assert send(ex).error.code == "response_too_large"


def test_streamed_oversized_response_without_length_is_stopped() -> None:
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(100):
            yield b"x" * 100

    ex, _ = executor(lambda r: httpx.Response(200, content=chunks()))
    assert send(ex).error.code == "response_too_large"


def test_compressed_bomb_is_stopped_after_decompression() -> None:
    bomb = gzip.compress(b"0" * 50_000)
    ex, _ = executor(lambda r: httpx.Response(200, content=bomb, headers={"Content-Encoding": "gzip"}))
    assert len(bomb) < 1000
    assert send(ex).error.code == "response_too_large"


def test_redirects_are_followed_and_every_hop_is_pinned() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/start":
            return httpx.Response(302, headers={"Location": "/next"})
        if request.url.path == "/next":
            return httpx.Response(301, headers={"Location": "https://other.example.com/final"})
        return httpx.Response(200, text="done")

    ex, rec = executor(handler)
    result = send(ex, url="https://api.example.com/start")
    assert result.response.status == 200
    assert result.response.body_text == "done"
    assert result.redirects == 2
    assert result.final_url == "https://other.example.com/final"
    assert [r.url.host for r in rec.requests] == [PUBLIC_V4, PUBLIC_V4, PUBLIC_V4_B]
    assert rec.requests[2].headers["host"] == "other.example.com"


@pytest.mark.parametrize("location", ["http://127.0.0.1:8000/", "http://internal.example.com/", "http://169.254.169.254/latest/", "ftp://api.example.com/"])
def test_redirect_to_a_blocked_address_is_not_followed(location: str) -> None:
    ex, rec = executor(lambda r: httpx.Response(302, headers={"Location": location}))
    result = send(ex)
    assert result.error.code == "redirect_blocked"
    assert len(rec.requests) == 1


def test_too_many_redirects_stop() -> None:
    ex, rec = executor(lambda r: httpx.Response(302, headers={"Location": "/again"}), max_redirects=3)
    result = send(ex)
    assert result.error.code == "too_many_redirects"
    assert len(rec.requests) == 4


def test_credentials_are_kept_on_the_same_site_and_dropped_on_another() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/a":
            return httpx.Response(302, headers={"Location": "/b"})
        if request.url.path == "/b":
            return httpx.Response(302, headers={"Location": "https://other.example.com/c"})
        return httpx.Response(200)

    ex, rec = executor(handler)
    send(ex, url="https://api.example.com/a", auth={"type": "api_key", "header_name": "X-Key", "value": "secret"},
         headers=[{"key": "Cookie", "value": "s=1"}, {"key": "Accept", "value": "*/*"}])
    same_site, other_site = rec.requests[1].headers, rec.requests[2].headers
    assert same_site["x-key"] == "secret" and same_site["cookie"] == "s=1"
    assert "x-key" not in other_site and "cookie" not in other_site
    assert other_site["accept"] == "*/*"


@pytest.mark.parametrize(("status", "method_after"), [(303, "GET"), (302, "GET"), (301, "GET"), (307, "POST"), (308, "POST")])
def test_post_redirects_follow_the_browser_rules(status: int, method_after: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, headers={"Location": "/done"}) if request.url.path == "/form" else httpx.Response(200)

    ex, rec = executor(handler)
    send(ex, method="POST", confirm_write=True, url="https://api.example.com/form", body='{"a": 1}')
    follow_up = rec.requests[1]
    assert follow_up.method == method_after
    assert (follow_up.content == b'{"a": 1}') is (method_after == "POST")
    assert ("content-type" in follow_up.headers) is (method_after == "POST")


def test_a_redirect_without_location_is_just_a_response() -> None:
    ex, _ = executor(lambda r: httpx.Response(302))
    assert send(ex).response.status == 302


@pytest.mark.parametrize(
    ("body", "ctype", "kind"),
    [
        (b"", "application/json", "empty"),
        (b'{"a": 1}', "application/json; charset=utf-8", "json"),
        (b'{"a": 1}', "application/problem+json", "json"),
        (b'{"broken": ', "application/json", "text"),
        (b"<h1>Hi</h1>", "text/html", "text"),
        (b"<a/>", "application/xml", "text"),
        (b"plain", "", "text"),
        (b"\x89PNG\r\n\x1a\n\x00\xff", "image/png", "binary"),
        (b"\xff\xfe\x00", "", "binary"),
    ],
)
def test_classify_body(body: bytes, ctype: str, kind: str) -> None:
    assert classify_body(body, ctype)[0] == kind


def test_text_uses_the_declared_charset() -> None:
    assert classify_body("café".encode("latin-1"), "text/plain; charset=latin-1")[2] == "café"
    assert classify_body(b"ok", "text/plain; charset=made-up")[2] == "ok"


def test_a_redirect_to_a_host_that_does_not_resolve_stops_cleanly() -> None:
    ex, rec = executor(lambda r: httpx.Response(302, headers={"Location": "https://nowhere.invalid/next"}))
    result = send(ex)
    assert result.error.code == "dns_failed" and len(rec.requests) == 1
