from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import ExecutionMode, TestCategory
from app.schemas.assertions import Assertion
from app.schemas.tests import TestRequest

MAX_GENERATED_TESTS = 15


class SanitisedExchange(BaseModel):
    model_config = ConfigDict(frozen=True)

    method: str
    url: str
    query_param_names: list[str]
    request_headers: list[tuple[str, str]]
    request_body: Any = None
    status: int | None
    response_headers: list[tuple[str, str]]
    response_body: Any = None
    body_included: bool
    time_ms: int | None
    error_code: str | None = None
    notes: list[str] = Field(default_factory=list)


class FailedRule(BaseModel):
    rule: str
    actual: str
    message: str


class SanitisedFailure(BaseModel):
    exchange: SanitisedExchange
    test_name: str
    failed_rules: list[FailedRule]


class GeneratedTest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    category: TestCategory
    execution_mode: ExecutionMode = ExecutionMode.VALIDATES_EXISTING_RESPONSE
    assertions: list[Assertion] = Field(min_length=1, max_length=20)
    request: TestRequest | None = None
    rationale: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def request_matches_mode(self) -> "GeneratedTest":
        if self.execution_mode == ExecutionMode.SENDS_NEW_REQUEST and self.request is None:
            raise ValueError("a sends_new_request test needs a request")
        if self.execution_mode == ExecutionMode.VALIDATES_EXISTING_RESPONSE and self.request is not None:
            raise ValueError("a validates_existing_response test has no request")
        return self


class TestGenerationResult(BaseModel):
    __test__ = False

    model_config = ConfigDict(extra="forbid")

    tests: list[GeneratedTest] = Field(min_length=1, max_length=MAX_GENERATED_TESTS)
    discarded: int = Field(default=0, ge=0)


class FailureAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=1000)
    causes: list[str] = Field(default_factory=list, max_length=5)
    suggestions: list[str] = Field(default_factory=list, max_length=5)
    confidence: float = Field(ge=0, le=1)


AIErrorCode = Literal["not_configured", "rate_limited", "quota_exhausted", "timeout", "invalid_output", "unavailable"]


class AIUnavailableError(Exception):
    def __init__(self, code: AIErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AIProvider(Protocol):
    name: str
    model: str
    is_mock: bool

    async def generate_tests(self, exchange: SanitisedExchange, documentation: str | None = None) -> TestGenerationResult:
        ...

    async def analyse_failure(self, failure: SanitisedFailure) -> FailureAnalysisResult:
        ...
