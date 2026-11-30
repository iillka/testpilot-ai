import asyncio
import base64
import json
import re
import time
from collections.abc import Callable

import httpx

from app.config import Settings
from app.errors import AppError
from app.schemas.common import ErrorBody
from app.schemas.requests import (
    WRITE_METHODS,
    ApiKeyAuth,
    BasicAuth,
    BearerAuth,
    ExecuteRequest,
    ExecuteResponse,
    ResponseData,
)
from app.services.url_guard import DnsResolutionError, Resolver, Target, UrlBlockedError, check_url, system_resolver

REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
CREDENTIAL_HEADERS = frozenset({"authorization", "cookie", "proxy-authorization"})
TEXT_TYPES = ("text/", "xml", "html", "javascript", "x-www-form-urlencoded", "csv", "yaml")
CHARSET = re.compile(r"charset=([\w.-]+)", re.IGNORECASE)

Headers = list[tuple[str, str]]


class _Failure(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _header(headers: Headers, name: str) -> str | None:
    name = name.lower()
    return next((v for k, v in headers if k.lower() == name), None)


def _without(headers: Headers, names: set[str] | frozenset[str]) -> Headers:
    return [(k, v) for k, v in headers if k.lower() not in names]


def _origin(target: Target) -> tuple[str, str, int]:
    return target.url.scheme, target.host, target.port


def _decode(body: bytes, content_type: str) -> str:
    match = CHARSET.search(content_type)
    try:
        return body.decode(match.group(1) if match else "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def classify_body(body: bytes, content_type: str) -> tuple[str, object, str | None]:
    if not body:
        return "empty", None, None
    ctype = content_type.lower()
    if "json" in ctype:
        text = _decode(body, ctype)
        try:
            return "json", json.loads(text), None
        except ValueError:
            return "text", None, text
    if any(t in ctype for t in TEXT_TYPES):
        return "text", None, _decode(body, ctype)
    if not ctype:
        try:
            return "text", None, body.decode("utf-8")
        except UnicodeDecodeError:
            pass
    return "binary", None, None


class RequestExecutor:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self.settings = settings
        self.transport = transport
        self.resolver = resolver
        self.clock = clock


    def _url(self, req: ExecuteRequest) -> httpx.URL:
        try:
            url = httpx.URL(req.url.strip())
        except (httpx.InvalidURL, ValueError, TypeError):
            raise AppError(400, "invalid_url", "This is not a valid URL.") from None
        for param in req.query_params:
            if param.enabled and param.key.strip():
                url = url.copy_add_param(param.key.strip(), param.value)
        return url

    def _body(self, req: ExecuteRequest, user_headers: Headers) -> tuple[bytes | None, str | None]:
        if not req.body:
            return None, None
        data = req.body.encode("utf-8")
        if len(data) > self.settings.max_request_body_bytes:
            raise AppError(413, "payload_too_large", f"The body is larger than {self.settings.max_request_body_bytes:,} bytes.")
        user_type = _header(user_headers, "content-type")
        if user_type is None or "json" in user_type.lower():
            try:
                json.loads(req.body)
            except ValueError:
                raise AppError(400, "invalid_json_body", "The body isn't valid JSON. Fix it, or add a Content-Type header for another format.") from None
        return data, None if user_type else "application/json"

    def _headers(self, req: ExecuteRequest) -> tuple[Headers, frozenset[str]]:
        headers: Headers = [(h.key, h.value) for h in req.headers if h.enabled and h.key]
        secret_names = set(CREDENTIAL_HEADERS)
        auth = req.auth
        if isinstance(auth, BearerAuth):
            token = auth.token.get_secret_value()
            headers = _without(headers, {"authorization"}) + [("Authorization", f"{auth.prefix} {token}".strip())]
        elif isinstance(auth, BasicAuth):
            raw = f"{auth.username}:{auth.password.get_secret_value()}".encode()
            headers = _without(headers, {"authorization"}) + [("Authorization", "Basic " + base64.b64encode(raw).decode("ascii"))]
        elif isinstance(auth, ApiKeyAuth):
            name = auth.header_name
            headers = _without(headers, {name.lower()}) + [(name, auth.value.get_secret_value())]
            secret_names.add(name.lower())
        if _header(headers, "user-agent") is None:
            headers.append(("User-Agent", f"TestPilot/{self.settings.app_version}"))
        return headers, frozenset(secret_names)


    async def _send_once(self, client: httpx.AsyncClient, method: str, target: Target, headers: Headers,
                         content: bytes | None, remaining: float) -> tuple[int, Headers, bytes]:
        extensions: dict[str, object] = {"timeout": httpx.Timeout(remaining).as_dict()}
        if target.url.scheme == "https" and not target.host_is_ip:
            extensions["sni_hostname"] = target.host
        request = client.build_request(method, target.pinned_url, headers=headers + [("Host", target.host_header)],
                                       content=content, extensions=extensions)
        limit = self.settings.max_response_bytes
        try:
            async with asyncio.timeout(remaining):
                response = await client.send(request, stream=True)
                try:
                    declared = response.headers.get("content-length", "")
                    if declared.isdigit() and int(declared) > limit:
                        raise _Failure("response_too_large", f"The response is larger than the {limit:,}-byte limit.")
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > limit:
                            raise _Failure("response_too_large", f"The response is larger than the {limit:,}-byte limit.")
                        chunks.append(chunk)
                finally:
                    await response.aclose()
        except (TimeoutError, httpx.TimeoutException):
            raise _Failure("timeout", f"No complete response within {self.settings.request_timeout_seconds:g} s.") from None
        except httpx.ConnectError as exc:
            if "CERTIFICATE_VERIFY_FAILED" in str(exc) or "SSL" in type(exc.__cause__).__name__:
                raise _Failure("tls_failed", f"The TLS certificate of {target.host} could not be verified.") from None
            raise _Failure("connection_failed", f"Could not connect to {target.host}.") from None
        except httpx.DecodingError:
            raise _Failure("decoding_failed", "The response body could not be decoded.") from None
        except httpx.HTTPError:
            raise _Failure("request_failed", "The request failed before a complete response arrived.") from None
        return response.status_code, list(response.headers.multi_items()), b"".join(chunks)

    async def execute(self, req: ExecuteRequest) -> ExecuteResponse:
        if req.method in WRITE_METHODS and not req.confirm_write:
            raise AppError(400, "write_confirmation_required",
                           f"{req.method} can create, change or delete data. Confirm the request (confirm_write) to send it.")
        url = self._url(req)
        headers, secret_names = self._headers(req)
        content, content_type = self._body(req, headers)
        if content_type:
            headers.append(("Content-Type", content_type))

        try:
            target = await check_url(str(url), self.settings, self.resolver)
        except UrlBlockedError as exc:
            raise AppError(400, "url_blocked", str(exc)) from None
        except DnsResolutionError as exc:
            return ExecuteResponse(error=ErrorBody(code="dns_failed", message=str(exc)), time_ms=0, final_url=str(url))

        timeout = self.settings.request_timeout_seconds
        start = self.clock()

        def elapsed_ms() -> int:
            return round((self.clock() - start) * 1000)

        method, redirects = req.method, 0
        try:
            async with httpx.AsyncClient(transport=self.transport, follow_redirects=False, trust_env=False, timeout=None) as client:
                while True:
                    remaining = timeout - (self.clock() - start)
                    if remaining <= 0:
                        raise _Failure("timeout", f"No complete response within {timeout:g} s.")
                    status, resp_headers, body = await self._send_once(client, method, target, headers, content, remaining)
                    location = _header(resp_headers, "location")
                    if status not in REDIRECT_STATUSES or not location or not self.settings.follow_redirects:
                        kind, parsed, text = classify_body(body, _header(resp_headers, "content-type") or "")
                        data = ResponseData(status=status, headers=resp_headers, body_kind=kind, body_json=parsed,  # type: ignore[arg-type]
                                            body_text=text, size_bytes=len(body))
                        return ExecuteResponse(response=data, time_ms=elapsed_ms(), redirects=redirects, final_url=str(target.url))

                    if redirects >= self.settings.max_redirects:
                        raise _Failure("too_many_redirects", f"Stopped after {self.settings.max_redirects} redirects.")
                    try:
                        next_target = await check_url(str(target.url.join(location)), self.settings, self.resolver)
                    except UrlBlockedError:
                        raise _Failure("redirect_blocked", "The API redirected to an address TestPilot doesn't call "
                                       "(private or local network, or not http/https).") from None
                    except DnsResolutionError as exc:
                        raise _Failure("dns_failed", str(exc)) from None
                    if _origin(next_target) != _origin(target):
                        headers = _without(headers, secret_names)
                    if status == 303 or (status in (301, 302) and method == "POST"):
                        method, content = "GET", None
                        headers = _without(headers, {"content-type"})
                    target, redirects = next_target, redirects + 1
        except _Failure as failure:
            return ExecuteResponse(error=ErrorBody(code=failure.code, message=failure.message),
                                   time_ms=elapsed_ms(), redirects=redirects, final_url=str(target.url))
