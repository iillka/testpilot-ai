import re
from typing import Any

from app.ai.base import (
    FailureAnalysisResult,
    GeneratedTest,
    SanitisedExchange,
    SanitisedFailure,
    TestGenerationResult,
)
from app.models.enums import TestCategory

MAX_FIELD_TESTS = 5
PLACEHOLDER_TYPE = re.compile(r"^<[a-z_]+:(string|integer|number|boolean|object|array|null)>$")


def _type_of_sanitised(value: Any) -> str | None:
    if isinstance(value, str):
        match = PLACEHOLDER_TYPE.match(value)
        if match:
            return match.group(1)
        return None if value.startswith("<") else "string"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return None


def _key_path(key: str) -> str:
    return f"$.{key}" if re.match(r"^[A-Za-z_][A-Za-z0-9_-]*$", key) else f'$["{key}"]'


class MockProvider:
    name = "mock"
    model = "mock"
    is_mock = True

    async def generate_tests(self, exchange: SanitisedExchange, documentation: str | None = None) -> TestGenerationResult:
        tests: list[GeneratedTest] = []
        status = exchange.status
        if status is not None:
            tests.append(GeneratedTest(
                name=f"Returns {status}", category=TestCategory.NORMAL,
                assertions=[{"type": "status_code", "expected": status}],  # type: ignore[list-item]
                rationale="The saved response had this status; it should stay the same.",
            ))
        content_type = next((v for k, v in exchange.response_headers if k == "content-type"), "")
        if "json" in content_type:
            tests.append(GeneratedTest(
                name="Responds with JSON", category=TestCategory.NORMAL,
                assertions=[{"type": "header", "name": "content-type", "operator": "contains", "expected": "application/json"}],  # type: ignore[list-item]
                rationale="Clients rely on the content type to parse the body.",
            ))
        body = exchange.response_body
        if isinstance(body, dict) and exchange.body_included:
            fields = [(k, _type_of_sanitised(v)) for k, v in body.items() if not k.startswith("<")][:MAX_FIELD_TESTS]
            typed = [(k, t) for k, t in fields if t is not None]
            if fields:
                tests.append(GeneratedTest(
                    name="Has the expected fields", category=TestCategory.NORMAL,
                    assertions=[{"type": "required_field", "path": _key_path(k)} for k, _ in fields],  # type: ignore[misc]
                    rationale="These fields were present in the saved response.",
                ))
            if typed:
                tests.append(GeneratedTest(
                    name="Fields have the right types", category=TestCategory.EDGE,
                    assertions=[{"type": "field_type", "path": _key_path(k), "expected": t} for k, t in typed],  # type: ignore[misc]
                    rationale="A changed type (e.g. a number sent as text) breaks clients.",
                ))
        if exchange.time_ms is not None:
            budget = max(1000, ((exchange.time_ms * 3) // 100 + 1) * 100)
            tests.append(GeneratedTest(
                name=f"Responds within {budget} ms", category=TestCategory.EDGE,
                assertions=[{"type": "response_time", "operator": "less_than", "expected_ms": budget}],  # type: ignore[list-item]
                rationale="A generous time budget catches big slow-downs without being flaky.",
            ))
        if not tests:
            tests.append(GeneratedTest(
                name="Returns a successful status", category=TestCategory.NORMAL,
                assertions=[{"type": "status_code", "operator": "between", "expected": [200, 299]}],  # type: ignore[list-item]
                rationale="No response was saved; start by checking for any 2xx status.",
            ))
        return TestGenerationResult.model_validate({"tests": [t.model_dump(mode="json") for t in tests]})

    async def analyse_failure(self, failure: SanitisedFailure) -> FailureAnalysisResult:
        rules = failure.failed_rules
        if not rules:
            return FailureAnalysisResult(summary="This is a mock analysis: no failed rules were given.", confidence=0.1)
        first = rules[0]
        causes = [f"{r.rule} failed: {r.message}" for r in rules[:3]]
        return FailureAnalysisResult(
            summary=f"This is a mock analysis. {len(rules)} rule(s) failed; the first was “{first.rule}” (got {first.actual}).",
            causes=causes,
            suggestions=["Check whether the API behaviour or the test's expectation changed.",
                         "Compare the saved response with the API documentation."],
            confidence=0.3,
        )
