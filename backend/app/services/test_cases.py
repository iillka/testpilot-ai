from typing import Any
from urllib.parse import urlencode

from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.errors import AppError
from app.models import ApiRequest, TestCase, TestResult
from app.models.enums import ExecutionMode, TestSource, TestStatus
from app.schemas.assertions import Assertion
from app.schemas.requests import WRITE_METHODS
from app.schemas.tests import AssertionResultOut, RequestReview, TestCaseCreate, TestCaseOut, TestCaseUpdate, TestRequest, TestResultOut
from app.services.redaction import is_sensitive_name, redact_body, redact_pairs, redact_url

_rules_adapter: TypeAdapter[list[Assertion]] = TypeAdapter(list[Assertion])


def _not_found() -> AppError:
    return AppError(404, "test_not_found", "No test with this id.")


def check_no_secrets(request: TestRequest) -> None:
    for header in request.headers:
        if header.key and is_sensitive_name(header.key):
            raise AppError(400, "secret_in_test", f"The header {header.key} looks like a credential. Tests are saved, so give "
                           "credentials when running the tests (auth), not inside the test.")
    for param in request.query_params:
        if param.key and is_sensitive_name(param.key):
            raise AppError(400, "secret_in_test", f"The query parameter {param.key} looks like a credential. Give credentials "
                           "when running the tests (auth), not inside the test.")
    if request.body and redact_body(request.body, len(request.body.encode()) + 1) != request.body:
        raise AppError(400, "secret_in_test", "The request body contains a password, token or key. Tests are saved, so use "
                       "made-up test values, or give credentials when running the tests.")


def full_url(request: dict[str, Any]) -> str:
    pairs = [(p["key"], p.get("value", "")) for p in request.get("query_params", []) if p.get("enabled", True) and p.get("key")]
    if not pairs:
        return str(request["url"])
    separator = "&" if "?" in request["url"] else "?"
    return f"{request['url']}{separator}{urlencode(pairs)}"


def review_of(request: dict[str, Any] | None) -> RequestReview | None:
    if not request:
        return None
    headers = [(h["key"], h.get("value", "")) for h in request.get("headers", []) if h.get("enabled", True) and h.get("key")]
    body = request.get("body")
    return RequestReview(
        method=request["method"],
        full_url=redact_url(full_url(request)),
        headers=[list(pair) for pair in redact_pairs(headers)],
        body=redact_body(body, len(body.encode()) + 1) if body else None,
        writes_data=request["method"] in WRITE_METHODS,
    )


def result_out(result: TestResult, name: str) -> TestResultOut:
    return TestResultOut(
        id=result.id, test_case_id=result.test_case_id, name=name, passed=result.passed, time_ms=result.time_ms,
        error_message=result.error_message, assertions=[AssertionResultOut(**a) for a in result.actual],
    )


def latest_results(db: Session, case_ids: list[int]) -> dict[int, TestResult]:
    if not case_ids:
        return {}
    newest = select(func.max(TestResult.id)).where(TestResult.test_case_id.in_(case_ids)).group_by(TestResult.test_case_id)
    rows = db.scalars(select(TestResult).options(selectinload(TestResult.run)).where(TestResult.id.in_(newest)))
    return {r.test_case_id: r for r in rows}


def to_outs(db: Session, cases: list[TestCase]) -> list[TestCaseOut]:
    latest = latest_results(db, [c.id for c in cases])
    return [to_out(c, latest.get(c.id)) for c in cases]


def to_out(case: TestCase, last: TestResult | None = None) -> TestCaseOut:
    rules = _rules_adapter.validate_python(case.assertions)
    fresh = last is not None and case.updated_at <= last.run.started_at
    return TestCaseOut(
        id=case.id, request_id=case.request_id, name=case.name, category=case.category, source=case.source,
        is_mock=case.is_mock, status=case.status, execution_mode=case.execution_mode, request=case.request_override,
        assertions=case.assertions, rules=[r.describe() for r in rules], review=review_of(case.request_override),
        last_result=result_out(last, case.name) if fresh and last is not None else None, created_at=case.created_at, updated_at=case.updated_at,
    )


def _dump_rules(rules: list[Any]) -> list[dict[str, Any]]:
    return _rules_adapter.dump_python(rules, mode="json")


def new_test_case(data: TestCaseCreate, *, source: TestSource = TestSource.MANUAL, is_mock: bool = False) -> TestCase:
    if data.request is not None:
        check_no_secrets(data.request)
    return TestCase(
        request_id=data.request_id, name=data.name, category=data.category, source=source, is_mock=is_mock,
        status=TestStatus.APPROVED if source == TestSource.MANUAL else TestStatus.PENDING,
        execution_mode=data.execution_mode,
        request_override=data.request.model_dump(mode="json") if data.request else None,
        assertions=_dump_rules(data.assertions),
    )


def create_test(db: Session, data: TestCaseCreate, *, source: TestSource = TestSource.MANUAL, is_mock: bool = False) -> TestCase:
    if db.get(ApiRequest, data.request_id) is None:
        raise AppError(404, "request_not_found", "No history entry with this id.")
    case = new_test_case(data, source=source, is_mock=is_mock)
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


def list_tests(db: Session, request_id: int | None = None, status: TestStatus | None = None) -> list[TestCase]:
    statement = select(TestCase).order_by(TestCase.id)
    if request_id is not None:
        statement = statement.where(TestCase.request_id == request_id)
    if status is not None:
        statement = statement.where(TestCase.status == status)
    return list(db.scalars(statement))


def get_test(db: Session, test_id: int) -> TestCase:
    case = db.get(TestCase, test_id)
    if case is None:
        raise _not_found()
    return case


def update_test(db: Session, test_id: int, data: TestCaseUpdate) -> TestCase:
    case = get_test(db, test_id)
    try:
        content_changed = _apply_changes(case, data)
    except AppError:
        db.rollback()
        raise
    if content_changed and case.source == TestSource.AI:
        case.status = TestStatus.PENDING
    db.commit()
    db.refresh(case)
    return case


def _apply_changes(case: TestCase, data: TestCaseUpdate) -> bool:
    changes = data.model_dump(exclude_unset=True)
    content_changed = False
    if "name" in changes and data.name is not None:
        case.name = data.name.strip()
    if "category" in changes and data.category is not None:
        case.category = data.category
    if "assertions" in changes and data.assertions is not None:
        case.assertions = _dump_rules(data.assertions)
        content_changed = True
    if "execution_mode" in changes and data.execution_mode is not None:
        case.execution_mode = data.execution_mode
        content_changed = True
    if "request" in changes:
        if data.request is not None:
            check_no_secrets(data.request)
        case.request_override = data.request.model_dump(mode="json") if data.request else None
        content_changed = True

    if case.execution_mode == ExecutionMode.SENDS_NEW_REQUEST and not case.request_override:
        raise AppError(422, "validation_error", "Invalid request. request: a sends_new_request test needs a request")
    if case.execution_mode == ExecutionMode.VALIDATES_EXISTING_RESPONSE and case.request_override:
        raise AppError(422, "validation_error", "Invalid request. request: a validates_existing_response test has no request")
    return content_changed


def set_status(db: Session, test_id: int, status: TestStatus, *, confirm_write: bool = False) -> TestCase:
    case = get_test(db, test_id)
    if (status == TestStatus.APPROVED and case.source == TestSource.AI and case.request_override
            and case.request_override["method"] in WRITE_METHODS and not confirm_write):
        raise AppError(400, "write_confirmation_required",
                       f"This AI-proposed test sends a {case.request_override['method']} request, which can change data. "
                       "Review the request and confirm it (confirm_write) to approve.")
    case.status = status
    db.commit()
    db.refresh(case)
    return case


def delete_test(db: Session, test_id: int) -> None:
    case = get_test(db, test_id)
    db.delete(case)
    db.commit()
