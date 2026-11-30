import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.base import AIProvider, GeneratedTest, SanitisedExchange
from app.ai.sanitizer import input_hash, sanitise_exchange
from app.config import Settings
from app.errors import AppError
from app.models import AiAnalysis, ApiRequest, TestCase
from app.models.enums import AnalysisKind, ExecutionMode, TestSource
from app.schemas.tests import GeneratedTestOut, GenerateTestsOut, GenerateTestsRequest, TestCaseCreate, TestRequest
from app.services import app_settings, test_cases
from app.services.test_engine import evaluate
from app.services.test_runner import snapshot_from_stored

logger = logging.getLogger("testpilot")

PLACEHOLDER = re.compile(r"[<>{}]|\[REDACTED\]|%3c|%3e|%7b|%7d", re.IGNORECASE)


def exchange_from_history(row: ApiRequest, *, include_bodies: bool, max_chars: int) -> SanitisedExchange:
    response = row.response
    kind = response.body_kind if response else "empty"
    body_json: Any = None
    body_text: str | None = None
    if response is not None and response.body:
        if kind == "json":
            try:
                body_json = json.loads(response.body)
            except ValueError:
                kind, body_text = "text", response.body
        elif kind == "text":
            body_text = response.body
    return sanitise_exchange(
        method=row.method.value,
        url=row.url,
        query_params=[(str(k), str(v)) for k, v in row.query_params],
        request_headers=[(str(k), str(v)) for k, v in row.headers],
        request_body=row.body,
        status=response.status_code if response else None,
        response_headers=[(str(k), str(v)) for k, v in response.headers] if response else [],
        response_body_kind=kind,
        response_body_json=body_json,
        response_body_text=body_text,
        time_ms=response.time_ms if response else None,
        error_code=response.error_code if response else None,
        include_bodies=include_bodies,
        max_chars=max_chars,
    )


def rebuild_on_original_host(proposed_url: str, original_url: str) -> str | None:
    try:
        proposed = urlsplit(proposed_url.strip())
        original = urlsplit(original_url)
    except ValueError:
        return None
    path = proposed.path or "/"
    if not path.startswith("/"):
        path = "/" + path
    if PLACEHOLDER.search(path) or PLACEHOLDER.search(proposed.query):
        return None
    host = original.netloc.rsplit("@", 1)[-1]
    return urlunsplit((original.scheme, host, path, proposed.query, ""))


def _has_placeholder(request: TestRequest) -> bool:
    return any(PLACEHOLDER.search(p.key) or PLACEHOLDER.search(p.value) for p in request.query_params)


def _fingerprint(execution_mode: str, request: Any, assertions: Any) -> str:
    return json.dumps([execution_mode, request, assertions], sort_keys=True, default=str)


@dataclass
class _Checked:
    accepted: list[tuple[TestCase, GeneratedTest]] = field(default_factory=list)
    discarded: int = 0
    duplicates: int = 0
    rehosted: int = 0


def check_proposals(proposals: list[GeneratedTest], source_row: ApiRequest, existing: list[TestCase], is_mock: bool) -> _Checked:
    checked = _Checked()
    seen = {_fingerprint(c.execution_mode.value, c.request_override, c.assertions) for c in existing}
    for proposal in proposals:
        request = proposal.request
        if request is not None:
            url = rebuild_on_original_host(request.url, source_row.url)
            if url is None or _has_placeholder(request):
                checked.discarded += 1
                continue
            if url != request.url:
                checked.rehosted += 1
            request = request.model_copy(update={"url": url})
        try:
            data = TestCaseCreate(request_id=source_row.id, name=proposal.name, category=proposal.category,
                                  assertions=proposal.assertions, execution_mode=proposal.execution_mode, request=request)
            row = test_cases.new_test_case(data, source=TestSource.AI, is_mock=is_mock)
        except (AppError, ValidationError):
            checked.discarded += 1
            continue
        key = _fingerprint(row.execution_mode.value, row.request_override, row.assertions)
        if key in seen:
            checked.duplicates += 1
            continue
        seen.add(key)
        checked.accepted.append((row, proposal))
    return checked


def _load(db: Session, request_id: int) -> tuple[ApiRequest, bool, list[TestCase]]:
    row = db.get(ApiRequest, request_id)
    if row is None:
        raise AppError(404, "request_not_found", "No history entry with this id.")
    existing = list(db.scalars(select(TestCase).where(TestCase.request_id == request_id)))
    _ = row.response
    return row, app_settings.send_response_bodies(db), existing


def failing_on_saved_response(proposal: GeneratedTest, row: ApiRequest) -> list[str]:
    if proposal.execution_mode != ExecutionMode.VALIDATES_EXISTING_RESPONSE:
        return []
    outcomes = evaluate(list(proposal.assertions), snapshot_from_stored(row.response))
    return [o.message for o in outcomes if not o.passed]


def _save(db: Session, row: ApiRequest, checked: _Checked, provider: AIProvider, exchange: SanitisedExchange,
          failing: list[list[str]]) -> int:
    for case, _ in checked.accepted:
        db.add(case)
    db.flush()
    count = len(checked.accepted)
    analysis = AiAnalysis(
        request_id=row.id, kind=AnalysisKind.TEST_GENERATION, provider=provider.name, model=provider.model,
        is_mock=provider.is_mock,
        summary=f"Proposed {count} new test{'s' if count != 1 else ''} (pending approval).",
        causes=[],
        suggestions=[{"test_case_id": case.id, "rationale": proposal.rationale, "fails_on_saved_response": fails}
                     for (case, proposal), fails in zip(checked.accepted, failing, strict=True)],
        confidence=None,
        input_hash=input_hash(exchange, "test_generation"),
    )
    db.add(analysis)
    db.commit()
    for case, _ in checked.accepted:
        db.refresh(case)
    return analysis.id


async def generate_tests(body: GenerateTestsRequest, db: Session, provider: AIProvider, settings: Settings) -> GenerateTestsOut:
    row, include_bodies, existing = await run_in_threadpool(_load, db, body.request_id)
    exchange = exchange_from_history(row, include_bodies=include_bodies, max_chars=settings.ai_max_input_chars)

    result = await provider.generate_tests(exchange, body.documentation)

    checked = check_proposals(result.tests, row, existing, provider.is_mock)
    failing = [failing_on_saved_response(proposal, row) for _, proposal in checked.accepted]
    analysis_id = await run_in_threadpool(_save, db, row, checked, provider, exchange, failing)
    discarded = result.discarded + checked.discarded
    if discarded:
        logger.info("Test generation: %d proposal(s) discarded", discarded)

    notes = list(exchange.notes)
    if checked.rehosted:
        notes.append(f"{checked.rehosted} proposed request URL(s) were moved to the original request's host "
                     "(the AI never sees the real host).")
    return GenerateTestsOut(
        analysis_id=analysis_id, provider=provider.name, model=provider.model, is_mock=provider.is_mock,
        created=[GeneratedTestOut(test=test_cases.to_out(case), rationale=proposal.rationale, fails_on_saved_response=fails)
                 for (case, proposal), fails in zip(checked.accepted, failing, strict=True)],
        discarded=discarded, duplicates=checked.duplicates, body_included=exchange.body_included, notes=notes,
    )
