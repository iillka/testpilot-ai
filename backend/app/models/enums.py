from enum import StrEnum

from sqlalchemy import Enum


class HttpMethod(StrEnum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"


class AuthType(StrEnum):
    NONE = "none"
    BEARER = "bearer"
    API_KEY = "api_key"
    BASIC = "basic"


class TestCategory(StrEnum):
    __test__ = False

    NORMAL = "normal"
    NEGATIVE = "negative"
    EDGE = "edge"


class TestSource(StrEnum):
    __test__ = False

    AI = "ai"
    MANUAL = "manual"


class TestStatus(StrEnum):
    __test__ = False

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ExecutionMode(StrEnum):
    VALIDATES_EXISTING_RESPONSE = "validates_existing_response"
    SENDS_NEW_REQUEST = "sends_new_request"


class AnalysisKind(StrEnum):
    TEST_GENERATION = "test_generation"
    FAILURE_ANALYSIS = "failure_analysis"
    RESPONSE_ANALYSIS = "response_analysis"


def db_enum(enum_class: type[StrEnum], name: str) -> Enum:
    return Enum(enum_class, name=name, values_callable=lambda e: [m.value for m in e], validate_strings=True)
