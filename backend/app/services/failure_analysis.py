from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.ai.base import AIProvider, FailureAnalysisResult, SanitisedExchange, SanitisedFailure
from app.ai.sanitizer import input_hash, sanitise_exchange, sanitise_failure
from app.config import Settings
from app.errors import AppError
from app.models import AiAnalysis, TestCase, TestResult
from app.models.enums import AnalysisKind, ExecutionMode
from app.schemas.tests import AnalysisOut
from app.services import app_settings
from app.services.test_engine import AssertionOutcome
from app.services.test_generation import exchange_from_history

PURPOSE = "failure_analysis"
NEW_REQUEST_NOTE = ("the response to this test's own request isn't stored with the result: "
                    "the AI saw the request and the failed rules only")


def _not_found() -> AppError:
    return AppError(404, "result_not_found", "No test result with this id.")


def _load_result(db: Session, result_id: int) -> TestResult:
    result = db.scalars(
        select(TestResult)
        .options(selectinload(TestResult.test_case).selectinload(TestCase.request))
        .where(TestResult.id == result_id)
    ).first()
    if result is None:
        raise _not_found()
    return result


def exchange_for(case: TestCase, *, include_bodies: bool, max_chars: int) -> SanitisedExchange:
    if case.execution_mode == ExecutionMode.VALIDATES_EXISTING_RESPONSE or not case.request_override:
        return exchange_from_history(case.request, include_bodies=include_bodies, max_chars=max_chars)
    request = case.request_override
    headers = [h for h in request.get("headers", []) if h.get("enabled", True) and h.get("key")]
    params = [p for p in request.get("query_params", []) if p.get("enabled", True) and p.get("key")]
    exchange = sanitise_exchange(
        method=request["method"], url=request["url"],
        query_params=[(p["key"], p.get("value", "")) for p in params],
        request_headers=[(h["key"], h.get("value", "")) for h in headers],
        request_body=request.get("body"), status=None,
        include_bodies=include_bodies, max_chars=max_chars,
    )
    return exchange.model_copy(update={"notes": [*exchange.notes, NEW_REQUEST_NOTE]})


def failure_for(result: TestResult, *, include_bodies: bool, max_chars: int) -> SanitisedFailure:
    outcomes = [AssertionOutcome(str(a["rule"]), bool(a["passed"]), str(a["actual"]), str(a["message"])) for a in result.actual]
    exchange = exchange_for(result.test_case, include_bodies=include_bodies, max_chars=max_chars)
    return sanitise_failure(exchange, result.test_case.name, outcomes)


def to_out(row: AiAnalysis, *, reused: bool = False, notes: list[str] | None = None) -> AnalysisOut:
    return AnalysisOut(
        id=row.id, test_result_id=row.test_result_id, kind=row.kind.value, provider=row.provider, model=row.model,
        is_mock=row.is_mock, summary=row.summary, causes=list(row.causes), suggestions=list(row.suggestions),
        confidence=row.confidence, created_at=row.created_at, reused=reused, notes=notes or [],
    )


def _prepare(db: Session, result_id: int, settings: Settings,
             provider: AIProvider) -> tuple[TestResult, SanitisedFailure, str, AiAnalysis | None]:
    result = _load_result(db, result_id)
    if result.passed:
        raise AppError(409, "result_passed", "This test passed. Only failed tests can be analysed.")
    failure = failure_for(result, include_bodies=app_settings.send_response_bodies(db), max_chars=settings.ai_max_input_chars)
    digest = input_hash(failure, PURPOSE)
    earlier = db.scalars(
        select(AiAnalysis)
        .where(AiAnalysis.test_result_id == result.id, AiAnalysis.kind == AnalysisKind.FAILURE_ANALYSIS,
               AiAnalysis.input_hash == digest, AiAnalysis.provider == provider.name, AiAnalysis.model == provider.model)
        .order_by(AiAnalysis.id.desc())
    ).first()
    return result, failure, digest, earlier


def _store(db: Session, result: TestResult, provider: AIProvider, digest: str, answer: FailureAnalysisResult) -> AiAnalysis:
    row = AiAnalysis(
        request_id=result.test_case.request_id, test_result_id=result.id, kind=AnalysisKind.FAILURE_ANALYSIS,
        provider=provider.name, model=provider.model, is_mock=provider.is_mock,
        summary=answer.summary, causes=answer.causes, suggestions=answer.suggestions,
        confidence=answer.confidence, input_hash=digest,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


async def analyse_result(result_id: int, db: Session, provider: AIProvider, settings: Settings) -> AnalysisOut:
    result, failure, digest, earlier = await run_in_threadpool(_prepare, db, result_id, settings, provider)
    notes = list(failure.exchange.notes)
    if earlier is not None:
        return to_out(earlier, reused=True, notes=notes)
    answer = await provider.analyse_failure(failure)
    row = await run_in_threadpool(_store, db, result, provider, digest, answer)
    return to_out(row, notes=notes)


def list_analyses(db: Session, result_id: int) -> list[AnalysisOut]:
    if db.get(TestResult, result_id) is None:
        raise _not_found()
    rows = db.scalars(select(AiAnalysis).where(AiAnalysis.test_result_id == result_id).order_by(AiAnalysis.id.desc()))
    return [to_out(row) for row in rows]
