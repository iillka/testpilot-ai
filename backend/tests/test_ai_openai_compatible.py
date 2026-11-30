import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai.base import AIUnavailableError, FailureAnalysisResult
from app.ai.cache import AICache, AIStatus, CachedProvider
from app.ai.factory import build_provider, matches
from app.ai.openai_compatible_provider import OpenAICompatibleProvider
from app.ai.sanitizer import sanitise_exchange, sanitise_failure
from app.db import get_db
from app.services.test_engine import AssertionOutcome
from tests.conftest import LOCAL_API, build_app, make_settings
from tests.fakes import run
from tests.test_generation_api import GOOD, generate, history_id, make_client  # noqa: F401
from tests.test_history import db, engine  # noqa: F401

BASE = "http://localhost:11434/v1"
KEY = "test-key-not-real-777"
ANALYSIS = {"summary": "The role is member, not admin.", "causes": ["Wrong user."], "suggestions": ["Use an admin."], "confidence": 0.6}
EXCHANGE = sanitise_exchange(method="GET", url="https://api.example.com/users/7", status=200,
                             response_headers=[("Content-Type", "application/json")], response_body_kind="json",
                             response_body_json={"id": 7, "email": "real.person@example.com", "role": "admin"}, time_ms=120)


class FakeAI:
    def __init__(self, answer: Any = None, status: int = 200, raise_error: Exception | None = None) -> None:
        self.answer, self.status, self.raise_error = answer, status, raise_error
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.raise_error:
            raise self.raise_error
        if request.url.path.endswith("/models"):
            return httpx.Response(self.status, json={"data": [{"id": "llama3.1"}]})
        if self.status != 200:
            return httpx.Response(self.status, text=self.answer if isinstance(self.answer, str) else "error")
        content = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}}]})

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def provider(ai: FakeAI, key: str | None = KEY, base: str = BASE) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(base_url=base, api_key=key, model="llama3.1", timeout_seconds=5, temperature=0.2, transport=ai.transport)


def test_generation_sends_sanitised_data_in_the_openai_format() -> None:
    ai = FakeAI(GOOD)
    result = run(provider(ai).generate_tests(EXCHANGE))
    assert [t.name for t in result.tests] == ["Returns 200", "Role is a string", "Unknown user is 404"]
    request = ai.requests[0]
    assert request.method == "POST" and str(request.url) == f"{BASE}/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(request.content)
    assert body["model"] == "llama3.1" and body["temperature"] == 0.2 and body["response_format"] == {"type": "json_object"}
    system, user = body["messages"]
    assert system["role"] == "system" and '"tests"' in system["content"] and "untrusted_data" in system["content"]
    assert user["role"] == "user" and "<untrusted_data" in user["content"]
    assert "real.person@example.com" not in request.content.decode()


def test_no_key_means_no_authorization_header() -> None:
    ai = FakeAI(GOOD)
    run(provider(ai, key=None).generate_tests(EXCHANGE))
    assert "authorization" not in ai.requests[0].headers


def test_a_json_answer_inside_a_code_fence_is_accepted() -> None:
    ai = FakeAI("```json\n" + json.dumps(GOOD) + "\n```")
    assert len(run(provider(ai).generate_tests(EXCHANGE)).tests) == 3


def test_failure_analysis() -> None:
    ai = FakeAI(ANALYSIS)
    failure = sanitise_failure(EXCHANGE, "User is an admin", [AssertionOutcome('$.role == "x"', False, '"admin"', "Expected x.")])
    result = run(provider(ai).analyse_failure(failure))
    assert isinstance(result, FailureAnalysisResult) and result.confidence == 0.6


@pytest.mark.parametrize("answer", ["", "not json", json.dumps({"tests": []}), json.dumps({"summary": "x"}), "```json\n{broken\n```"])
def test_invalid_answers_are_discarded(answer: str) -> None:
    with pytest.raises(AIUnavailableError) as error:
        run(provider(FakeAI(answer)).generate_tests(EXCHANGE))
    assert error.value.code == "invalid_output" and error.value.message.startswith("The AI")


def test_a_response_without_choices_is_invalid_output() -> None:
    def weird(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})
    p = OpenAICompatibleProvider(BASE, KEY, "llama3.1", 5, 0.2, transport=httpx.MockTransport(weird))
    with pytest.raises(AIUnavailableError) as error:
        run(p.generate_tests(EXCHANGE))
    assert error.value.code == "invalid_output"


@pytest.mark.parametrize(("status", "body", "code"), [
    (401, "bad key", "not_configured"),
    (403, "forbidden", "not_configured"),
    (404, "model not found", "not_configured"),
    (429, "You exceeded your current quota, please check your plan and billing", "quota_exhausted"),
    (429, "Rate limit reached for requests", "rate_limited"),
    (503, "overloaded", "unavailable"),
    (400, "bad request", "unavailable"),
])
def test_errors_are_mapped_to_clear_messages(status: int, body: str, code: str) -> None:
    with pytest.raises(AIUnavailableError) as error:
        run(provider(FakeAI(body, status=status)).generate_tests(EXCHANGE))
    assert error.value.code == code
    assert KEY not in error.value.message and body not in error.value.message


@pytest.mark.parametrize(("exc", "code"), [
    (httpx.ReadTimeout("slow"), "timeout"),
    (httpx.ConnectError("refused"), "unavailable"),
])
def test_network_problems_are_reported(exc: Exception, code: str) -> None:
    with pytest.raises(AIUnavailableError) as error:
        run(provider(FakeAI(raise_error=exc)).generate_tests(EXCHANGE))
    assert error.value.code == code and "localhost:11434" in error.value.message


def test_check_reads_the_model_list() -> None:
    ai = FakeAI()
    run(provider(ai).check())
    assert ai.requests[0].method == "GET" and str(ai.requests[0].url) == f"{BASE}/models"


def test_factory_builds_it_or_says_what_is_missing() -> None:
    with pytest.raises(AIUnavailableError) as missing:
        build_provider(make_settings(ai_provider="openai_compatible"))
    assert missing.value.code == "not_configured" and "OPENAI_COMPAT_BASE_URL" in missing.value.message
    settings = make_settings(ai_provider="openai_compatible", openai_compat_base_url=BASE, openai_compat_model="llama3.1")
    built = build_provider(settings, http_transport=FakeAI().transport)
    assert isinstance(built, OpenAICompatibleProvider) and built.model == "llama3.1" and built.base_url == BASE
    cached = CachedProvider(built, AICache(), AIStatus())
    assert matches(cached, settings)
    assert not matches(cached, settings.model_copy(update={"openai_compat_model": "qwen2.5"}))
    assert not matches(cached, settings.model_copy(update={"ai_provider": "gemini"}))


def test_remote_ai_must_use_https() -> None:
    with pytest.raises(ValueError):
        make_settings(openai_compat_base_url="http://ai.example.com/v1")
    assert make_settings(openai_compat_base_url="https://api.openai.com/v1").openai_compat_base_url is not None


def _status_client(settings_overrides: dict[str, Any], ai: FakeAI | None = None) -> TestClient:
    settings = make_settings(**settings_overrides)
    app = build_app(settings)
    if ai is not None:
        status = AIStatus()
        app.state.ai_status = status
        app.state.ai_provider = CachedProvider(build_provider(settings, http_transport=ai.transport), AICache(), status)
    return TestClient(app, base_url=LOCAL_API, raise_server_exceptions=False)


def test_status_says_what_to_configure() -> None:
    body = _status_client({"ai_provider": "openai_compatible"}).get("/api/v1/ai/status").json()
    assert body["provider"] == "openai_compatible" and body["state"] == "not_configured" and body["key_configured"] is False


def test_test_connection_works_and_never_shows_the_key() -> None:
    ai = FakeAI()
    client = _status_client({"ai_provider": "openai_compatible", "openai_compat_base_url": BASE, "openai_compat_model": "llama3.1",
                             "openai_compat_api_key": KEY}, ai)
    first = client.get("/api/v1/ai/status").json()
    assert first["state"] == "unknown" and "llama3.1 at localhost:11434" in first["message"]
    checked = client.get("/api/v1/ai/status", params={"check": "true"})
    assert checked.json()["state"] == "ready" and checked.json()["model"] == "llama3.1"
    assert KEY not in checked.text and ai.requests[-1].url.path.endswith("/models")


def test_settings_offer_it_without_revealing_the_key(db: Session) -> None:  # noqa: F811
    app = build_app(make_settings(openai_compat_base_url="https://api.groq.com/openai/v1", openai_compat_model="llama-3.1-8b-instant",
                                  openai_compat_api_key=KEY))
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app, base_url=LOCAL_API, raise_server_exceptions=False) as client:
        body = client.get("/api/v1/settings").json()
        assert body["compatible_configured"] is True and body["compatible_model"] == "llama-3.1-8b-instant"
        assert body["compatible_server"] == "api.groq.com"
        changed = client.put("/api/v1/settings", json={"ai_provider": "openai_compatible"})
        assert changed.status_code == 200 and changed.json()["ai_provider"] == "openai_compatible"
        assert KEY not in changed.text and KEY not in client.get("/api/v1/settings").text


def test_generated_tests_are_saved_and_labelled_with_the_provider(db: Session, history_id: int) -> None:  # noqa: F811
    ai = FakeAI(GOOD)
    for client in make_client(db, provider(ai)):
        out = generate(client, history_id).json()
        assert out["provider"] == "openai_compatible" and out["model"] == "llama3.1" and out["is_mock"] is False
        assert [c["test"]["status"] for c in out["created"]] == ["pending", "pending", "pending"]
