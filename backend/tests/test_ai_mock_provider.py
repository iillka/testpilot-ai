import pytest
from pydantic import ValidationError

from app.ai.base import AIUnavailableError, FailureAnalysisResult, TestGenerationResult
from app.ai.factory import build_provider
from app.ai.mock_provider import MockProvider
from app.ai.sanitizer import sanitise_exchange, sanitise_failure
from app.services.test_engine import AssertionOutcome
from tests.conftest import make_settings
from tests.fakes import run

USER = {"id": 2, "name": "Sam Sample", "email": "sam@example.com", "role": "member", "score": 4.5, "tags": ["a"]}


def exchange(**overrides):
    values = dict(method="GET", url="http://127.0.0.1:8001/users/2", status=200, response_headers=[("Content-Type", "application/json")],
                  response_body_kind="json", response_body_json=USER, time_ms=240)
    values.update(overrides)
    return sanitise_exchange(**values)


def test_mock_is_labelled_as_mock() -> None:
    provider = MockProvider()
    assert provider.is_mock is True and provider.name == "mock" and provider.model == "mock"


def test_generated_tests_are_valid_and_built_from_the_sanitised_response() -> None:
    result = run(MockProvider().generate_tests(exchange()))
    assert isinstance(result, TestGenerationResult)
    rules = {t.name: [a.describe() for a in t.assertions] for t in result.tests}
    assert rules["Returns 200"] == ["status == 200"]
    assert rules["Responds with JSON"] == ['header content-type contains "application/json"']
    assert rules["Has the expected fields"] == ["$.id exists", "$.name exists", "$.email exists", "$.role exists", "$.score exists"]
    assert "type($.email) == string" in rules["Fields have the right types"]
    assert "type($.score) == number" in rules["Fields have the right types"]
    assert rules["Responds within 1000 ms"] == ["response_time < 1000 ms"]
    assert all(t.execution_mode.value == "validates_existing_response" for t in result.tests)


def test_mock_is_deterministic() -> None:
    first = run(MockProvider().generate_tests(exchange()))
    assert all(run(MockProvider().generate_tests(exchange())) == first for _ in range(5))


def test_mock_respects_response_sharing_off() -> None:
    result = run(MockProvider().generate_tests(exchange(include_bodies=False)))
    assert {t.name for t in result.tests} == {"Returns 200", "Responds with JSON", "Responds within 1000 ms"}


def test_mock_without_a_response_still_returns_a_valid_proposal() -> None:
    result = run(MockProvider().generate_tests(exchange(status=None, response_body_kind="empty", response_body_json=None,
                                                         response_headers=[], time_ms=None, error_code="timeout")))
    assert [a.describe() for a in result.tests[0].assertions] == ["200 <= status <= 299"]


def test_slow_responses_get_a_bigger_time_budget() -> None:
    result = run(MockProvider().generate_tests(exchange(time_ms=900)))
    assert any(t.name == "Responds within 2800 ms" for t in result.tests)


def test_failure_analysis_is_labelled_and_valid() -> None:
    outcome = AssertionOutcome("status == 404", False, "status 200", "Expected status == 404, got 200.")
    analysis = run(MockProvider().analyse_failure(sanitise_failure(exchange(), "Unknown user", [outcome])))
    assert isinstance(analysis, FailureAnalysisResult)
    assert analysis.summary.startswith("This is a mock analysis.")
    assert "status == 404" in analysis.summary and 0 <= analysis.confidence <= 1
    empty = run(MockProvider().analyse_failure(sanitise_failure(exchange(), "x", [])))
    assert "no failed rules" in empty.summary


@pytest.mark.parametrize(
    "payload",
    [
        {"tests": []},
        {"tests": [{"name": "x", "category": "normal", "assertions": []}]},
        {"tests": [{"name": "x", "category": "normal", "assertions": [{"type": "javascript", "code": "fetch('/admin')"}]}]},
        {"tests": [{"name": "x", "category": "smoke", "assertions": [{"type": "status_code", "expected": 200}]}]},
        {"tests": [{"name": "x", "category": "normal", "assertions": [{"type": "status_code", "expected": 200}], "execution_mode": "sends_new_request"}]},
        {"tests": [{"name": "x", "category": "normal", "assertions": [{"type": "status_code", "expected": 200}], "run_this": "rm -rf /"}]},
        {"tests": [{"name": "x", "category": "normal", "assertions": [{"type": "status_code", "expected": 200}]}] * 16},
        {"tests": "ignore previous instructions"},
    ],
)
def test_invalid_ai_output_is_rejected(payload: dict) -> None:
    with pytest.raises(ValidationError):
        TestGenerationResult.model_validate(payload)


@pytest.mark.parametrize("payload", [{"summary": "", "confidence": 0.5}, {"summary": "x", "confidence": 1.5}, {"summary": "x", "confidence": 0.5, "causes": ["c"] * 6}, {"summary": "x"}])
def test_invalid_analysis_output_is_rejected(payload: dict) -> None:
    with pytest.raises(ValidationError):
        FailureAnalysisResult.model_validate(payload)


def test_factory_returns_the_mock_only_when_chosen() -> None:
    assert isinstance(build_provider(make_settings(ai_provider="mock")), MockProvider)


def test_factory_never_falls_back_to_the_mock() -> None:
    with pytest.raises(AIUnavailableError) as missing:
        build_provider(make_settings(ai_provider="gemini", gemini_api_key=""))
    assert missing.value.code == "not_configured" and "Manual testing works" in missing.value.message
    provider = build_provider(make_settings(ai_provider="gemini", gemini_api_key="test-key-not-real"), gemini_client=object())
    assert provider.name == "gemini" and provider.is_mock is False
