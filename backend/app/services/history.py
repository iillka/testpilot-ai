import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.config import Settings
from app.models import ApiRequest, ApiResponse
from app.models.enums import AuthType, HttpMethod
from app.schemas.history import StatusClass
from app.schemas.requests import ApiKeyAuth, ExecuteRequest, ExecuteResponse
from app.services.redaction import redact_body, redact_json, redact_pairs, redact_text, redact_url, truncate

logger = logging.getLogger("testpilot")

STATUS_RANGES: dict[str, tuple[int, int]] = {"2xx": (200, 299), "3xx": (300, 399), "4xx": (400, 499), "5xx": (500, 599)}


@dataclass(frozen=True)
class HistoryFilters:
    query: str | None = None
    method: HttpMethod | None = None
    status_class: StatusClass | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None
    limit: int = 50
    offset: int = 0


def _utc_naive(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def build_history_rows(req: ExecuteRequest, result: ExecuteResponse, settings: Settings) -> ApiRequest:
    limit = settings.history_max_body_bytes
    extra = [req.auth.header_name] if isinstance(req.auth, ApiKeyAuth) else []

    request = ApiRequest(
        method=HttpMethod(req.method),
        url=truncate(redact_url(req.url, extra), 2000),
        query_params=[list(p) for p in redact_pairs(((p.key, p.value) for p in req.query_params if p.enabled and p.key), extra)],
        headers=[list(h) for h in redact_pairs(((h.key, h.value) for h in req.headers if h.enabled and h.key), extra)],
        body=redact_body(req.body, limit, extra),
        auth_type=AuthType(req.auth.type),
    )

    response = ApiResponse(
        time_ms=result.time_ms,
        redirects=result.redirects,
        final_url=truncate(redact_url(result.final_url, extra), 2000),
        error_code=result.error.code if result.error else None,
        error_message=redact_text(result.error.message)[:500] if result.error else None,
        headers=[],
        body_kind="empty",
        size_bytes=0,
    )
    if result.response is not None:
        data = result.response
        response.status_code = data.status
        response.headers = [list(h) for h in redact_pairs(data.headers, extra)]
        response.body_kind = data.body_kind
        response.size_bytes = data.size_bytes
        if data.body_kind == "json":
            response.body = truncate(json.dumps(redact_json(data.body_json, extra), ensure_ascii=False), limit)
        elif data.body_kind == "text" and data.body_text is not None:
            response.body = truncate(redact_text(data.body_text), limit)
    request.response = response
    return request


def save_execution(db: Session, req: ExecuteRequest, result: ExecuteResponse, settings: Settings) -> int | None:
    try:
        row = build_history_rows(req, result, settings)
        db.add(row)
        db.commit()
        return row.id
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Could not save request history: %s", type(exc).__name__)
        return None


def _filtered(statement: Select, filters: HistoryFilters) -> Select:
    if filters.query:
        text = filters.query.strip()
        conditions = [ApiRequest.url.contains(text, autoescape=True)]
        if text.upper() in HttpMethod.__members__:
            conditions.append(ApiRequest.method == HttpMethod(text.upper()))
        statement = statement.where(or_(*conditions))
    if filters.method:
        statement = statement.where(ApiRequest.method == filters.method)
    if filters.status_class == "error":
        statement = statement.where(ApiResponse.status_code.is_(None))
    elif filters.status_class:
        low, high = STATUS_RANGES[filters.status_class]
        statement = statement.where(ApiResponse.status_code.between(low, high))
    if filters.created_from:
        statement = statement.where(ApiRequest.created_at >= _utc_naive(filters.created_from))
    if filters.created_to:
        statement = statement.where(ApiRequest.created_at < _utc_naive(filters.created_to))
    return statement


def list_history(db: Session, filters: HistoryFilters) -> tuple[list[tuple[ApiRequest, ApiResponse | None]], int]:
    base = select(ApiRequest, ApiResponse).outerjoin(ApiResponse, ApiResponse.request_id == ApiRequest.id)
    statement = _filtered(base, filters)
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows = db.execute(
        statement.order_by(ApiRequest.created_at.desc(), ApiRequest.id.desc()).limit(filters.limit).offset(filters.offset)
    ).all()
    return [(r[0], r[1]) for r in rows], total


def get_history(db: Session, request_id: int) -> ApiRequest | None:
    return db.scalars(select(ApiRequest).options(selectinload(ApiRequest.response)).where(ApiRequest.id == request_id)).first()


def delete_history(db: Session, request_id: int) -> bool:
    deleted = db.execute(delete(ApiRequest).where(ApiRequest.id == request_id)).rowcount
    db.commit()
    return deleted > 0


def clear_history(db: Session) -> int:
    deleted = db.execute(delete(ApiRequest)).rowcount
    db.commit()
    return deleted
