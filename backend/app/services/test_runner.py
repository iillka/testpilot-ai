import json
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi.concurrency import run_in_threadpool
from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import Settings
from app.errors import AppError
from app.models import ApiResponse, TestCase, TestResult, TestRun
from app.models.enums import ExecutionMode, TestStatus
from app.schemas.assertions import Assertion, HeaderAssertion
from app.schemas.requests import WRITE_METHODS, ExecuteRequest
from app.schemas.tests import RunOut, RunTestsRequest
from app.services import history, test_cases
from app.services.json_path import parse_path
from app.services.limits import RequestLimiter
from app.services.redaction import REDACTED, is_sensitive_name, redact_text
from app.services.request_executor import RequestExecutor
from app.services.test_engine import AssertionOutcome, ResponseSnapshot, all_passed, evaluate

_rules_adapter: TypeAdapter[list[Assertion]] = TypeAdapter(list[Assertion])


@dataclass
class _Planned:
    case_id: int
    name: str
    mode: ExecutionMode
    rules: list[Assertion]
    stored: ResponseSnapshot | None
    request: dict | None


def snapshot_from_stored(response: ApiResponse | None) -> ResponseSnapshot:
    if response is None:
        return ResponseSnapshot(status=None, error_code="no_saved_response")
    body_kind, body_json = response.body_kind, None
    if body_kind == "json" and response.body:
        try:
            body_json = json.loads(response.body)
        except ValueError:
            body_kind = "text"
    return ResponseSnapshot(status=response.status_code, headers=[tuple(h) for h in response.headers],  # type: ignore[misc]
                            body_kind=body_kind, body_json=body_json, time_ms=response.time_ms, error_code=response.error_code)


def plan_run(db: Session, req: RunTestsRequest, settings: Settings) -> list[_Planned]:
    ids = list(dict.fromkeys(req.test_ids))
    if len(ids) > settings.max_tests_per_run:
        raise AppError(400, "too_many_tests", f"At most {settings.max_tests_per_run} tests per run.")
    cases = {c.id: c for c in db.scalars(select(TestCase).options(selectinload(TestCase.request)).where(TestCase.id.in_(ids)))}
    missing = [i for i in ids if i not in cases]
    if missing:
        raise AppError(404, "test_not_found", f"No test with id {', '.join(map(str, missing))}.")
    unapproved = [i for i in ids if cases[i].status != TestStatus.APPROVED]
    if unapproved:
        raise AppError(409, "test_not_approved", f"Only approved tests can run. Approve test {', '.join(map(str, unapproved))} first.")
    writes = [i for i in ids if cases[i].request_override and cases[i].request_override["method"] in WRITE_METHODS]
    if writes and not req.confirm_writes:
        raise AppError(400, "write_confirmation_required",
                       f"Test {', '.join(map(str, writes))} sends POST/PUT/PATCH/DELETE requests that can change data. "
                       "Confirm them (confirm_writes) to run.")

    planned = []
    for i in ids:
        case = cases[i]
        stored = None
        if case.execution_mode == ExecutionMode.VALIDATES_EXISTING_RESPONSE:
            stored = snapshot_from_stored(db.scalar(select(ApiResponse).where(ApiResponse.request_id == case.request_id)))
        planned.append(_Planned(case.id, case.name, case.execution_mode, _rules_adapter.validate_python(case.assertions),
                                stored, case.request_override))
    return planned


async def _fresh_snapshot(item: _Planned, req: RunTestsRequest, db: Session, executor: RequestExecutor,
                          limiter: RequestLimiter, settings: Settings) -> ResponseSnapshot:
    execute = ExecuteRequest.model_validate({**(item.request or {}), "auth": req.auth, "confirm_write": True})
    try:
        async with limiter.slot():
            result = await executor.execute(execute)
    except AppError as exc:
        return ResponseSnapshot(status=None, error_code=exc.code)
    await run_in_threadpool(history.save_execution, db, execute, result, settings)
    if result.response is None:
        return ResponseSnapshot(status=None, error_code=result.error.code if result.error else "no_response")
    r = result.response
    return ResponseSnapshot(status=r.status, headers=r.headers, body_kind=r.body_kind, body_json=r.body_json, time_ms=result.time_ms)


def _reads_a_secret(rule: Assertion) -> bool:
    if isinstance(rule, HeaderAssertion):
        return is_sensitive_name(rule.name)
    path = getattr(rule, "path", None)
    if path is None:
        return False
    return any(isinstance(part, str) and is_sensitive_name(part, short_param_names=False) for part in parse_path(path))


def _stored_outcome(rule: Assertion, outcome: AssertionOutcome) -> dict[str, object]:
    actual, message = outcome.actual, outcome.message
    if _reads_a_secret(rule) and actual not in ("missing", "absent"):
        message = message.replace(actual, REDACTED)
        actual = REDACTED
    return {"rule": outcome.rule, "passed": outcome.passed, "actual": redact_text(actual), "message": redact_text(message)}


def _save_run(db: Session, started: datetime, outcomes: list[tuple[_Planned, ResponseSnapshot, list]]) -> int:
    run = TestRun(started_at=started, finished_at=datetime.now(UTC).replace(tzinfo=None), total=len(outcomes))
    db.add(run)
    db.flush()
    for item, snapshot, results in outcomes:
        passed = all_passed(results)
        stored = [_stored_outcome(rule, outcome) for rule, outcome in zip(item.rules, results, strict=True)]
        first_failure = next((s["message"] for s in stored if not s["passed"]), None)
        db.add(TestResult(
            run_id=run.id, test_case_id=item.case_id, passed=passed, time_ms=snapshot.time_ms,
            expected=[r.rule for r in results], actual=stored,
            error_message=str(first_failure)[:500] if first_failure else None,
        ))
        run.passed += int(passed)
        run.failed += int(not passed)
    db.commit()
    return run.id


async def run_tests(req: RunTestsRequest, db: Session, executor: RequestExecutor, limiter: RequestLimiter, settings: Settings) -> RunOut:
    planned = await run_in_threadpool(plan_run, db, req, settings)
    started = datetime.now(UTC).replace(tzinfo=None)
    outcomes = []
    for item in planned:
        snapshot = item.stored if item.stored is not None else await _fresh_snapshot(item, req, db, executor, limiter, settings)
        outcomes.append((item, snapshot, evaluate(item.rules, snapshot)))
    run_id = await run_in_threadpool(_save_run, db, started, outcomes)
    return await run_in_threadpool(get_run, db, run_id)


def get_run(db: Session, run_id: int) -> RunOut:
    run = db.scalars(select(TestRun).options(selectinload(TestRun.results).selectinload(TestResult.test_case))
                     .where(TestRun.id == run_id)).first()
    if run is None:
        raise AppError(404, "run_not_found", "No test run with this id.")
    results = [
        test_cases.result_out(r, r.test_case.name)
        for r in sorted(run.results, key=lambda r: r.id)
    ]
    return RunOut(id=run.id, started_at=run.started_at, finished_at=run.finished_at, total=run.total,
                  passed=run.passed, failed=run.failed, results=results)
