import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.assertions import Assertion
from app.services.json_path import PathError, parse_path, resolve
from app.services.test_engine import ResponseSnapshot, all_passed, evaluate, evaluate_one, json_type, schema_errors

RULES = TypeAdapter(list[Assertion])

BODY = {
    "id": 42, "email": "alex@example.com", "role": "admin", "active": True, "score": 9.5, "nickname": None,
    "tags": ["a", "b"], "profile": {"city": "Baku", "langs": ["az", "en"]}, "items": [{"id": 1}, {"id": "2"}],
    "full name": "Alex Example", "count": 0,
}
OK = ResponseSnapshot(status=200, headers=[("content-type", "application/json; charset=utf-8"), ("set-cookie", "a=1"), ("set-cookie", "b=2")],
                      body_kind="json", body_json=BODY, time_ms=180)


def rule(data: dict):
    return RULES.validate_python([data])[0]


def check(data: dict, snapshot: ResponseSnapshot = OK):
    return evaluate_one(rule(data), snapshot)


@pytest.mark.parametrize(
    ("path", "segments"),
    [("$", []), ("$.email", ["email"]), ("$.profile.city", ["profile", "city"]), ("$.items[1].id", ["items", 1, "id"]),
     ('$["full name"]', ["full name"]), ('$["a\\"b"]', ['a"b']), ("$.content-type", ["content-type"])],
)
def test_parse_path(path: str, segments: list) -> None:
    assert parse_path(path) == segments


@pytest.mark.parametrize("path", ["email", "$.", "$..email", "$[*]", "$.a[?(@.x)]", "$.items[-1]", "$['single']", "$." + "a." * 30 + "b", "$" + "x" * 300])
def test_invalid_paths(path: str) -> None:
    with pytest.raises(PathError):
        parse_path(path)


@pytest.mark.parametrize(
    ("path", "found", "value"),
    [("$", True, BODY), ("$.id", True, 42), ("$.nickname", True, None), ("$.profile.langs[1]", True, "en"),
     ('$["full name"]', True, "Alex Example"), ("$.missing", False, None), ("$.tags[5]", False, None),
     ("$.email.inner", False, None), ("$.tags.name", False, None), ("$.profile[0]", False, None)],
)
def test_resolve(path: str, found: bool, value: object) -> None:
    assert resolve(BODY, path) == (found, value)


@pytest.mark.parametrize(
    ("data", "passed"),
    [
        ({"type": "status_code", "expected": 200}, True),
        ({"type": "status_code", "expected": 201}, False),
        ({"type": "status_code", "operator": "not_equals", "expected": 500}, True),
        ({"type": "status_code", "operator": "one_of", "expected": [200, 204]}, True),
        ({"type": "status_code", "operator": "between", "expected": [200, 299]}, True),
        ({"type": "status_code", "operator": "between", "expected": [400, 499]}, False),
        ({"type": "required_field", "path": "$.email"}, True),
        ({"type": "required_field", "path": "$.nickname"}, True),
        ({"type": "required_field", "path": "$.phone"}, False),
        ({"type": "field_type", "path": "$.id", "expected": "integer"}, True),
        ({"type": "field_type", "path": "$.id", "expected": "number"}, True),
        ({"type": "field_type", "path": "$.score", "expected": "integer"}, False),
        ({"type": "field_type", "path": "$.active", "expected": "integer"}, False),
        ({"type": "field_type", "path": "$.items[1].id", "expected": "integer"}, False),
        ({"type": "field_type", "path": "$.nickname", "expected": "null"}, True),
        ({"type": "field_type", "path": "$.tags", "expected": "array"}, True),
        ({"type": "field_type", "path": "$.profile", "expected": "object"}, True),
        ({"type": "field_value", "path": "$.role", "expected": "admin"}, True),
        ({"type": "field_value", "path": "$.role", "expected": "Admin"}, False),
        ({"type": "field_value", "path": "$.id", "expected": 42.0}, True),
        ({"type": "field_value", "path": "$.id", "expected": "42"}, False),
        ({"type": "field_value", "path": "$.active", "expected": 1}, False),
        ({"type": "field_value", "path": "$.count", "expected": False}, False),
        ({"type": "field_value", "path": "$.profile", "expected": {"city": "Baku", "langs": ["az", "en"]}}, True),
        ({"type": "field_value", "path": "$.role", "operator": "not_equals", "expected": "guest"}, True),
        ({"type": "field_value", "path": "$.email", "operator": "contains", "expected": "@example.com"}, True),
        ({"type": "field_value", "path": "$.tags", "operator": "contains", "expected": "b"}, True),
        ({"type": "field_value", "path": "$.tags", "operator": "contains", "expected": "z"}, False),
        ({"type": "field_value", "path": "$.id", "operator": "contains", "expected": 4}, False),
        ({"type": "field_value", "path": "$.role", "operator": "one_of", "expected": ["admin", "member"]}, True),
        ({"type": "field_value", "path": "$.score", "operator": "greater_than", "expected": 9}, True),
        ({"type": "field_value", "path": "$.score", "operator": "less_than", "expected": 9}, False),
        ({"type": "field_value", "path": "$.role", "operator": "greater_than", "expected": 1}, False),
        ({"type": "field_value", "path": "$.active", "operator": "greater_than", "expected": 0}, False),
        ({"type": "field_value", "path": "$.missing", "expected": 1}, False),
        ({"type": "response_time", "expected_ms": 500}, True),
        ({"type": "response_time", "expected_ms": 180}, False),
        ({"type": "response_time", "operator": "less_than_or_equal", "expected_ms": 180}, True),
        ({"type": "header", "name": "Content-Type"}, True),
        ({"type": "header", "name": "x-missing", "operator": "not_exists"}, True),
        ({"type": "header", "name": "content-type", "operator": "contains", "expected": "APPLICATION/JSON"}, True),
        ({"type": "header", "name": "content-type", "operator": "equals", "expected": "application/json"}, False),
        ({"type": "header", "name": "set-cookie", "operator": "equals", "expected": "b=2"}, True),
        ({"type": "header", "name": "x-missing", "operator": "equals", "expected": "1"}, False),
    ],
)
def test_rules(data: dict, passed: bool) -> None:
    outcome = check(data)
    assert outcome.passed is passed, outcome
    assert (outcome.message == "") is passed


def test_failure_messages_say_what_was_expected_and_found() -> None:
    outcome = check({"type": "status_code", "expected": 404})
    assert outcome.rule == "status == 404"
    assert outcome.actual == "status 200"
    assert outcome.message == "Expected status == 404, got 200."
    assert check({"type": "field_type", "path": "$.active", "expected": "integer"}).message == "$.active is boolean, expected integer."


SCHEMA = {
    "type": "object",
    "required": ["id", "email", "profile"],
    "properties": {
        "id": {"type": "integer"},
        "role": {"enum": ["admin", "member"]},
        "profile": {"type": "object", "required": ["city"], "properties": {"langs": {"type": "array", "items": {"type": "string"}}}},
        "items": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "integer"}}}},
    },
}


def test_json_structure_reports_every_problem_with_its_location() -> None:
    assert schema_errors(BODY, {k: v for k, v in SCHEMA.items() if k != "properties"} | {"properties": {"profile": SCHEMA["properties"]["profile"]}}) == []
    errors = schema_errors(BODY, SCHEMA)
    assert errors == ["$.items[1].id should be integer, got string"]
    outcome = check({"type": "json_structure", "schema": SCHEMA})
    assert not outcome.passed and outcome.actual == "1 problem(s)"


def test_json_structure_missing_fields_and_wrong_root() -> None:
    assert schema_errors({"id": 1}, {"type": "object", "required": ["id", "email"]}) == ["$.email is missing"]
    assert schema_errors([1, 2], {"type": "object"}) == ["$ should be object, got array"]
    assert schema_errors(None, {"type": ["object", "null"]}) == []


def test_every_rule_fails_clearly_when_no_response_arrived() -> None:
    nothing = ResponseSnapshot(status=None, error_code="timeout")
    outcome = check({"type": "status_code", "expected": 200}, nothing)
    assert not outcome.passed
    assert outcome.actual == "no response (timeout)"
    assert "timeout" in outcome.message


@pytest.mark.parametrize("kind", ["text", "binary", "empty"])
def test_body_rules_fail_when_the_body_is_not_json(kind: str) -> None:
    snapshot = ResponseSnapshot(status=200, body_kind=kind, time_ms=10)
    outcome = check({"type": "required_field", "path": "$.id"}, snapshot)
    assert not outcome.passed and "not JSON" in outcome.message
    assert check({"type": "status_code", "expected": 200}, snapshot).passed


def test_a_test_passes_only_if_it_has_rules_and_all_pass() -> None:
    good = [rule({"type": "status_code", "expected": 200}), rule({"type": "response_time", "expected_ms": 500})]
    assert all_passed(evaluate(good, OK)) is True
    assert all_passed(evaluate(good + [rule({"type": "required_field", "path": "$.x"})], OK)) is False
    assert all_passed(evaluate([], OK)) is False


def test_the_same_input_always_gives_the_same_result() -> None:
    rules = RULES.validate_python([{"type": "json_structure", "schema": SCHEMA}, {"type": "field_value", "path": "$.tags", "operator": "contains", "expected": "a"}])
    assert all(evaluate(rules, OK) == evaluate(rules, OK) for _ in range(20))


@pytest.mark.parametrize(("value", "name"), [(None, "null"), (True, "boolean"), (1, "integer"), (1.0, "integer"), (1.5, "number"), ("x", "string"), ([], "array"), ({}, "object")])
def test_json_type(value: object, name: str) -> None:
    assert json_type(value) == name


@pytest.mark.parametrize(
    "data",
    [
        {"type": "status_code", "expected": 99},
        {"type": "status_code", "operator": "equals", "expected": [200, 201]},
        {"type": "status_code", "operator": "between", "expected": [300, 200]},
        {"type": "required_field", "path": "email"},
        {"type": "field_type", "path": "$.a", "expected": "int"},
        {"type": "field_value", "path": "$.a", "operator": "less_than", "expected": True},
        {"type": "field_value", "path": "$.a", "operator": "one_of", "expected": "admin"},
        {"type": "field_value", "path": "$.a", "operator": "matches", "expected": ".*"},
        {"type": "json_structure", "schema": {"type": "object", "pattern": ".*"}},
        {"type": "json_structure", "schema": {"type": "decimal"}},
        {"type": "json_structure", "schema": {"properties": {"a": {"$ref": "#"}}}},
        {"type": "response_time", "expected_ms": 0},
        {"type": "header", "name": "Bad Name"},
        {"type": "header", "name": "X-A", "operator": "contains"},
        {"type": "status_code", "expected": 200, "code": "import os"},
        {"type": "javascript", "code": "expect(res.status).toBe(200)"},
    ],
)
def test_invalid_rules_are_rejected(data: dict) -> None:
    with pytest.raises(ValidationError):
        rule(data)


def test_rules_round_trip_through_json() -> None:
    original = [{"type": "json_structure", "schema": SCHEMA}, {"type": "header", "name": "X-A", "operator": "equals", "expected": "1"}]
    dumped = RULES.dump_python(RULES.validate_python(original), mode="json")
    assert dumped[0]["schema"] == SCHEMA
    assert RULES.validate_python(dumped) == RULES.validate_python(original)
