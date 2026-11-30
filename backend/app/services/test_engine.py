import json
from dataclasses import dataclass, field
from typing import Any

from app.schemas.assertions import (
    FieldTypeAssertion,
    FieldValueAssertion,
    HeaderAssertion,
    JsonStructureAssertion,
    RequiredFieldAssertion,
    ResponseTimeAssertion,
    StatusCodeAssertion,
)
from app.services.json_path import resolve

AnyAssertion = (StatusCodeAssertion | RequiredFieldAssertion | FieldTypeAssertion | FieldValueAssertion
                | JsonStructureAssertion | ResponseTimeAssertion | HeaderAssertion)


@dataclass(frozen=True)
class ResponseSnapshot:
    status: int | None
    headers: list[tuple[str, str]] = field(default_factory=list)
    body_kind: str = "empty"
    body_json: Any = None
    time_ms: int | None = None
    error_code: str | None = None


@dataclass(frozen=True)
class AssertionOutcome:
    rule: str
    passed: bool
    actual: str
    message: str


def json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "integer" if value.is_integer() else "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _matches_type(value: Any, expected: str) -> bool:
    actual = json_type(value)
    return actual == expected or (expected == "number" and actual == "integer")


def _show(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 200 else text[:197] + "…"


def _equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def schema_errors(value: Any, schema: dict[str, Any], where: str = "$") -> list[str]:
    errors: list[str] = []
    kinds = schema.get("type")
    if kinds is not None:
        allowed = kinds if isinstance(kinds, list) else [kinds]
        if not any(_matches_type(value, k) for k in allowed):
            return [f"{where} should be {' or '.join(allowed)}, got {json_type(value)}"]
    if "enum" in schema and not any(_equal(value, option) for option in schema["enum"]):
        errors.append(f"{where} should be one of {_show(schema['enum'])}, got {_show(value)}")
    if isinstance(value, dict):
        errors += [f"{where}.{name} is missing" for name in schema.get("required", []) if name not in value]
        for name, sub in schema.get("properties", {}).items():
            if name in value:
                errors += schema_errors(value[name], sub, f"{where}.{name}")
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors += schema_errors(item, schema["items"], f"{where}[{i}]")
    return errors


def _no_body(snapshot: ResponseSnapshot) -> str | None:
    if snapshot.body_kind != "json":
        return f"the response body is not JSON ({snapshot.body_kind})"
    return None


def evaluate_one(rule: AnyAssertion, snapshot: ResponseSnapshot) -> AssertionOutcome:
    description = rule.describe()

    def result(passed: bool, actual: str, message: str = "") -> AssertionOutcome:
        return AssertionOutcome(description, passed, actual, "" if passed else message)

    if snapshot.status is None:
        reason = snapshot.error_code or "no response"
        return result(False, f"no response ({reason})", f"No response arrived ({reason}), so this rule can't pass.")

    if isinstance(rule, StatusCodeAssertion):
        status = snapshot.status
        if rule.operator == "equals":
            ok = status == rule.expected
        elif rule.operator == "not_equals":
            ok = status != rule.expected
        elif rule.operator == "one_of":
            ok = status in rule.expected  # type: ignore[operator]
        else:
            low, high = rule.expected  # type: ignore[misc]
            ok = low <= status <= high
        return result(ok, f"status {status}", f"Expected {description}, got {status}.")

    if isinstance(rule, ResponseTimeAssertion):
        ms = snapshot.time_ms
        if ms is None:
            return result(False, "unknown", "The response time is unknown.")
        ok = ms < rule.expected_ms if rule.operator == "less_than" else ms <= rule.expected_ms
        return result(ok, f"{ms} ms", f"Took {ms} ms; expected {description}.")

    if isinstance(rule, HeaderAssertion):
        values = [v for k, v in snapshot.headers if k.lower() == rule.name.lower()]
        shown = _show(values[0] if len(values) == 1 else values) if values else "absent"
        if rule.operator == "exists":
            return result(bool(values), shown, f"Header {rule.name.lower()} is missing.")
        if rule.operator == "not_exists":
            return result(not values, shown, f"Header {rule.name.lower()} is present but shouldn't be.")
        if not values:
            return result(False, shown, f"Header {rule.name.lower()} is missing.")
        expected = rule.expected or ""
        if rule.operator == "equals":
            ok = any(v == expected for v in values)
        else:
            ok = any(expected.lower() in v.lower() for v in values)
        return result(ok, shown, f"Expected {description}, got {shown}.")

    problem = _no_body(snapshot)
    if problem:
        return result(False, snapshot.body_kind, f"Can't check: {problem}.")

    if isinstance(rule, JsonStructureAssertion):
        errors = schema_errors(snapshot.body_json, rule.schema_)
        shown = "matches" if not errors else f"{len(errors)} problem(s)"
        return result(not errors, shown, "; ".join(errors[:5]) + (f" (+{len(errors) - 5} more)" if len(errors) > 5 else ""))

    found, value = resolve(snapshot.body_json, rule.path)

    if isinstance(rule, RequiredFieldAssertion):
        return result(found, _show(value) if found else "missing", f"{rule.path} is missing.")

    if not found:
        return result(False, "missing", f"{rule.path} is missing.")

    if isinstance(rule, FieldTypeAssertion):
        actual_type = json_type(value)
        return result(_matches_type(value, rule.expected), actual_type, f"{rule.path} is {actual_type}, expected {rule.expected}.")

    op, expected = rule.operator, rule.expected
    if op == "equals":
        ok = _equal(value, expected)
    elif op == "not_equals":
        ok = not _equal(value, expected)
    elif op == "one_of":
        ok = any(_equal(value, option) for option in expected)
    elif op == "contains":
        if isinstance(value, str) and isinstance(expected, str):
            ok = expected in value
        elif isinstance(value, list):
            ok = any(_equal(item, expected) for item in value)
        else:
            return result(False, _show(value), f"contains works on text and lists; {rule.path} is {json_type(value)}.")
    else:
        if isinstance(value, bool) or not isinstance(value, int | float):
            return result(False, _show(value), f"{rule.path} is {json_type(value)}, not a number.")
        ok = value > expected if op == "greater_than" else value < expected
    return result(ok, _show(value), f"Expected {description}, got {_show(value)}.")


def evaluate(rules: list[AnyAssertion], snapshot: ResponseSnapshot) -> list[AssertionOutcome]:
    return [evaluate_one(rule, snapshot) for rule in rules]


def all_passed(outcomes: list[AssertionOutcome]) -> bool:
    return bool(outcomes) and all(o.passed for o in outcomes)
