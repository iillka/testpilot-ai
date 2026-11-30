from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.services.app_settings import get_effective_settings
from app.db import get_db
from app.errors import AppError
from app.models.enums import HttpMethod
from app.schemas.common import ErrorResponse
from app.schemas.history import ClearHistoryResult, HistoryDetail, HistoryItem, HistoryPage, StatusClass
from app.schemas.requests import ExecuteRequest, ExecuteResponse
from app.services import history
from app.services.limits import RequestLimiter
from app.services.request_executor import RequestExecutor

router = APIRouter(prefix="/requests", tags=["requests"])

NOT_FOUND = {404: {"model": ErrorResponse, "description": "No history entry with this id"}}


def get_request_executor(settings: Annotated[Settings, Depends(get_effective_settings)]) -> RequestExecutor:
    return RequestExecutor(settings)


def get_request_limiter(request: Request) -> RequestLimiter:
    limiter: RequestLimiter = request.app.state.request_limiter
    return limiter


@router.post(
    "/execute",
    summary="Send an HTTP request",
    responses={
        400: {"model": ErrorResponse, "description": "Blocked or invalid URL, invalid JSON body, or write not confirmed"},
        413: {"model": ErrorResponse, "description": "Request body too large"},
        422: {"model": ErrorResponse, "description": "Invalid input"},
        429: {"model": ErrorResponse, "description": "Rate or concurrency limit reached"},
    },
)
async def execute_request(
    body: ExecuteRequest,
    executor: Annotated[RequestExecutor, Depends(get_request_executor)],
    limiter: Annotated[RequestLimiter, Depends(get_request_limiter)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ExecuteResponse:
    async with limiter.slot():
        result = await executor.execute(body)
    result.history_id = await run_in_threadpool(history.save_execution, db, body, result, settings)
    return result


@router.get("", summary="List request history")
def list_requests(
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str | None, Query(max_length=200, description="Text in the URL, or a method name")] = None,
    method: HttpMethod | None = None,
    status_class: Annotated[StatusClass | None, Query(description="2xx, 3xx, 4xx, 5xx, or error (no response)")] = None,
    created_from: Annotated[datetime | None, Query(alias="from", description="ISO date-time, inclusive")] = None,
    created_to: Annotated[datetime | None, Query(alias="to", description="ISO date-time, exclusive")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> HistoryPage:
    filters = history.HistoryFilters(q, method, status_class, created_from, created_to, limit, offset)
    rows, total = history.list_history(db, filters)
    items = [
        HistoryItem(
            id=req.id, method=req.method, url=req.url, created_at=req.created_at,
            status_code=resp.status_code if resp else None, time_ms=resp.time_ms if resp else None,
            size_bytes=resp.size_bytes if resp else None, error_code=resp.error_code if resp else None,
        )
        for req, resp in rows
    ]
    return HistoryPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/{request_id}", summary="Get one history entry", responses=NOT_FOUND)
def get_request(request_id: int, db: Annotated[Session, Depends(get_db)]) -> HistoryDetail:
    row = history.get_history(db, request_id)
    if row is None:
        raise AppError(404, "request_not_found", "No history entry with this id.")
    response = None
    if row.response is not None:
        r = row.response
        response = {
            "status_code": r.status_code, "headers": r.headers, "body_kind": r.body_kind, "body": r.body,
            "size_bytes": r.size_bytes, "time_ms": r.time_ms, "redirects": r.redirects, "final_url": r.final_url,
            "error_code": r.error_code, "error_message": r.error_message,
        }
    return HistoryDetail.model_validate({
        "id": row.id,
        "request": {"method": row.method, "url": row.url, "query_params": row.query_params, "headers": row.headers,
                    "body": row.body, "auth_type": row.auth_type, "created_at": row.created_at},
        "response": response,
    })


@router.delete("/{request_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete one history entry", responses=NOT_FOUND)
def delete_request(request_id: int, db: Annotated[Session, Depends(get_db)]) -> Response:
    if not history.delete_history(db, request_id):
        raise AppError(404, "request_not_found", "No history entry with this id.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("", summary="Clear all history",
               responses={400: {"model": ErrorResponse, "description": "confirm=true missing"}})
def clear_requests(db: Annotated[Session, Depends(get_db)], confirm: bool = False) -> ClearHistoryResult:
    if not confirm:
        raise AppError(400, "confirmation_required", "Clearing history can't be undone. Repeat the request with confirm=true.")
    return ClearHistoryResult(deleted=history.clear_history(db))
