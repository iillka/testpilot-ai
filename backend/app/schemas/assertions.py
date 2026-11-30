import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.json_path import PathError, parse_path

JsonType = Literal["string", "integer", "number", "boolean", "object", "array", "null"]
JSON_TYPES: frozenset[str] = frozenset({"string", "integer", "number", "boolean", "object", "array", "null"})
SCHEMA_KEYWORDS = frozenset({"type", "required", "properties", "items", "enum"})
MAX_SCHEMA_DEPTH = 10


def _short(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 60 else text[:57] + "…"


class _Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _PathRule(_Rule):
    path: str

    @field_validator("path")
    @classmethod
    def valid_path(cls, path: str) -> str:
        try:
            parse_path(path)
        except PathError as exc:
            raise ValueError(str(exc)) from None
        return path


class StatusCodeAssertion(_Rule):
    type: Literal["status_code"]
    operator: Literal["equals", "not_equals", "one_of", "between"] = "equals"
    expected: int | list[int]

    @model_validator(mode="after")
    def check_expected(self) -> "StatusCodeAssertion":
        values = self.expected if isinstance(self.expected, list) else [self.expected]
        if not all(100 <= v <= 599 for v in values):
            raise ValueError("status codes are between 100 and 599")
        if self.operator in ("equals", "not_equals") and isinstance(self.expected, list):
            raise ValueError(f"{self.operator} needs one status code")
        if self.operator == "one_of" and not (isinstance(self.expected, list) and 1 <= len(self.expected) <= 20):
            raise ValueError("one_of needs a list of 1–20 status codes")
        if self.operator == "between" and not (isinstance(self.expected, list) and len(self.expected) == 2 and self.expected[0] <= self.expected[1]):
            raise ValueError("between needs [lowest, highest]")
        return self

    def describe(self) -> str:
        if self.operator == "equals":
            return f"status == {self.expected}"
        if self.operator == "not_equals":
            return f"status != {self.expected}"
        if self.operator == "one_of":
            return f"status in {self.expected}"
        low, high = self.expected  # type: ignore[misc]
        return f"{low} <= status <= {high}"


class RequiredFieldAssertion(_PathRule):
    type: Literal["required_field"]

    def describe(self) -> str:
        return f"{self.path} exists"


class FieldTypeAssertion(_PathRule):
    type: Literal["field_type"]
    expected: JsonType

    def describe(self) -> str:
        return f"type({self.path}) == {self.expected}"


class FieldValueAssertion(_PathRule):
    type: Literal["field_value"]
    operator: Literal["equals", "not_equals", "contains", "one_of", "greater_than", "less_than"] = "equals"
    expected: Any

    @model_validator(mode="after")
    def check_expected(self) -> "FieldValueAssertion":
        if self.operator in ("greater_than", "less_than") and (isinstance(self.expected, bool) or not isinstance(self.expected, int | float)):
            raise ValueError(f"{self.operator} needs a number")
        if self.operator == "one_of" and not (isinstance(self.expected, list) and 1 <= len(self.expected) <= 50):
            raise ValueError("one_of needs a list of 1–50 values")
        if len(json.dumps(self.expected)) > 2000:
            raise ValueError("expected value is too large (max 2000 characters as JSON)")
        return self

    def describe(self) -> str:
        symbols = {"equals": "==", "not_equals": "!=", "greater_than": ">", "less_than": "<"}
        if self.operator in symbols:
            return f"{self.path} {symbols[self.operator]} {_short(self.expected)}"
        if self.operator == "contains":
            return f"{self.path} contains {_short(self.expected)}"
        return f"{self.path} in {_short(self.expected)}"


def check_schema(schema: Any, depth: int = 0) -> None:
    if depth > MAX_SCHEMA_DEPTH:
        raise ValueError(f"schema is nested more than {MAX_SCHEMA_DEPTH} levels")
    if not isinstance(schema, dict):
        raise ValueError("a schema must be an object")
    unknown = set(schema) - SCHEMA_KEYWORDS
    if unknown:
        raise ValueError(f"unsupported schema keywords: {', '.join(sorted(unknown))} (supported: {', '.join(sorted(SCHEMA_KEYWORDS))})")
    kinds = schema.get("type")
    if kinds is not None:
        kinds_list = kinds if isinstance(kinds, list) else [kinds]
        if not kinds_list or not all(k in JSON_TYPES for k in kinds_list):
            raise ValueError(f"type must be one of {', '.join(sorted(JSON_TYPES))}")
    if "required" in schema and not (isinstance(schema["required"], list) and all(isinstance(r, str) for r in schema["required"])):
        raise ValueError("required must be a list of field names")
    if "properties" in schema:
        if not isinstance(schema["properties"], dict):
            raise ValueError("properties must be an object")
        for sub in schema["properties"].values():
            check_schema(sub, depth + 1)
    if "items" in schema:
        check_schema(schema["items"], depth + 1)
    if "enum" in schema and not (isinstance(schema["enum"], list) and 1 <= len(schema["enum"]) <= 50):
        raise ValueError("enum must be a list of 1–50 values")


class JsonStructureAssertion(_Rule):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, serialize_by_alias=True)

    type: Literal["json_structure"]
    schema_: dict[str, Any] = Field(alias="schema")

    @field_validator("schema_")
    @classmethod
    def valid_schema(cls, schema: dict[str, Any]) -> dict[str, Any]:
        check_schema(schema)
        if len(json.dumps(schema)) > 10_000:
            raise ValueError("schema is too large (max 10,000 characters as JSON)")
        return schema

    def describe(self) -> str:
        required = self.schema_.get("required")
        return f"body matches schema (required: {', '.join(required)})" if required else "body matches schema"


class ResponseTimeAssertion(_Rule):
    type: Literal["response_time"]
    operator: Literal["less_than", "less_than_or_equal"] = "less_than"
    expected_ms: int = Field(gt=0, le=600_000)

    def describe(self) -> str:
        return f"response_time {'<' if self.operator == 'less_than' else '<='} {self.expected_ms} ms"


class HeaderAssertion(_Rule):
    type: Literal["header"]
    name: str = Field(min_length=1, max_length=256, pattern=r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
    operator: Literal["exists", "not_exists", "equals", "contains"] = "exists"
    expected: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def check_expected(self) -> "HeaderAssertion":
        if self.operator in ("equals", "contains") and self.expected is None:
            raise ValueError(f"{self.operator} needs an expected value")
        return self

    def describe(self) -> str:
        name = self.name.lower()
        if self.operator == "exists":
            return f"header {name} exists"
        if self.operator == "not_exists":
            return f"header {name} is absent"
        return f'header {name} {"==" if self.operator == "equals" else "contains"} "{self.expected}"'


Assertion = Annotated[
    StatusCodeAssertion | RequiredFieldAssertion | FieldTypeAssertion | FieldValueAssertion
    | JsonStructureAssertion | ResponseTimeAssertion | HeaderAssertion,
    Field(discriminator="type"),
]
