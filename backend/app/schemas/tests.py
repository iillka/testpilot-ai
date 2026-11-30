from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import ExecutionMode, TestCategory, TestSource, TestStatus
from app.schemas.assertions import Assertion
from app.schemas.requests import Auth, HeaderIn, HttpMethod, KeyValueIn, NoAuth

MAX_RULES_PER_TEST = 20


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class TestRequest(BaseModel):
    __test__ = False

    method: HttpMethod
    url: str = Field(min_length=1, max_length=2048)
    query_params: list[KeyValueIn] = Field(default_factory=list, max_length=50)
    headers: list[HeaderIn] = Field(default_factory=list, max_length=50)
    body: str | None = Field(default=None, max_length=100_000)


class TestCaseCreate(BaseModel):
    __test__ = False

    request_id: int = Field(gt=0, description="The history entry this test belongs to")
    name: str = Field(min_length=1, max_length=200)
    category: TestCategory = TestCategory.NORMAL
    assertions: list[Assertion] = Field(min_length=1, max_length=MAX_RULES_PER_TEST)
    execution_mode: ExecutionMode = ExecutionMode.VALIDATES_EXISTING_RESPONSE
    request: TestRequest | None = None

    @field_validator("name")
    @classmethod
    def trimmed(cls, name: str) -> str:
        if not name.strip():
            raise ValueError("name can't be blank")
        return name.strip()

    @model_validator(mode="after")
    def request_matches_mode(self) -> "TestCaseCreate":
        if self.execution_mode == ExecutionMode.SENDS_NEW_REQUEST and self.request is None:
            raise ValueError("a sends_new_request test needs a request")
        if self.execution_mode == ExecutionMode.VALIDATES_EXISTING_RESPONSE and self.request is not None:
            raise ValueError("a validates_existing_response test checks the saved response and has no request")
        return self


class TestCaseUpdate(BaseModel):
    __test__ = False

    name: str | None = Field(default=None, min_length=1, max_length=200)
    category: TestCategory | None = None
    assertions: list[Assertion] | None = Field(default=None, min_length=1, max_length=MAX_RULES_PER_TEST)
    execution_mode: ExecutionMode | None = None
    request: TestRequest | None = None


class RequestReview(BaseModel):
    method: str
    full_url: str
    headers: list[list[str]]
    body: str | None
    writes_data: bool
    auth: str = "Credentials are not part of the test: you give them when running, and they are never stored."


class AssertionResultOut(BaseModel):
    rule: str
    passed: bool
    actual: str
    message: str


class TestResultOut(BaseModel):
    __test__ = False

    id: int
    test_case_id: int
    name: str
    passed: bool
    time_ms: int | None
    error_message: str | None
    assertions: list[AssertionResultOut]


class TestCaseOut(BaseModel):
    __test__ = False

    id: int
    request_id: int
    name: str
    category: TestCategory
    source: TestSource
    is_mock: bool
    status: TestStatus
    execution_mode: ExecutionMode
    request: dict[str, Any] | None
    assertions: list[dict[str, Any]]
    rules: list[str]
    review: RequestReview | None = None
    last_result: TestResultOut | None = None
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def as_utc(cls, value: datetime) -> datetime:
        return _utc(value)


class RunTestsRequest(BaseModel):
    test_ids: list[int] = Field(min_length=1, max_length=500)
    confirm_writes: bool = False
    auth: Auth = Field(default_factory=NoAuth)


class RunOut(BaseModel):
    id: int
    started_at: datetime
    finished_at: datetime | None
    total: int
    passed: int
    failed: int
    results: list[TestResultOut]

    @field_validator("started_at", "finished_at")
    @classmethod
    def as_utc(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _utc(value)


class ApproveTestRequest(BaseModel):
    confirm_write: bool = False


MAX_DOCUMENTATION_INPUT = 20_000


class GenerateTestsRequest(BaseModel):
    request_id: int = Field(gt=0, description="The history entry to propose tests for")
    documentation: str | None = Field(default=None, max_length=MAX_DOCUMENTATION_INPUT)


class GeneratedTestOut(BaseModel):
    test: TestCaseOut
    rationale: str
    fails_on_saved_response: list[str] = Field(default_factory=list)


class GenerateTestsOut(BaseModel):
    analysis_id: int
    provider: str
    model: str
    is_mock: bool
    created: list[GeneratedTestOut]
    discarded: int
    duplicates: int
    body_included: bool
    notes: list[str]


class AnalysisOut(BaseModel):
    id: int
    test_result_id: int | None
    kind: str
    provider: str
    model: str
    is_mock: bool
    summary: str
    causes: list[str]
    suggestions: list[str]
    confidence: float | None
    created_at: datetime
    reused: bool = False
    notes: list[str] = Field(default_factory=list)

    @field_validator("created_at")
    @classmethod
    def as_utc(cls, value: datetime) -> datetime:
        return _utc(value)
