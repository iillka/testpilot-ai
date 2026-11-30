from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.ai.cache import CachedProvider
from app.ai.factory import get_ai_provider
from app.config import Settings, get_settings
from app.db import get_db
from app.models.enums import TestStatus
from app.routers.requests import get_request_executor, get_request_limiter
from app.schemas.common import ErrorResponse
from app.schemas.tests import (
    ApproveTestRequest,
    GenerateTestsOut,
    GenerateTestsRequest,
    RunOut,
    RunTestsRequest,
    TestCaseCreate,
    TestCaseOut,
    TestCaseUpdate,
)
from app.services import test_cases, test_generation, test_runner
from app.services.limits import RequestLimiter
from app.services.request_executor import RequestExecutor

router = APIRouter(tags=["tests"])
NOT_FOUND = {404: {"model": ErrorResponse, "description": "Not found"}}


@router.get("/tests", summary="List tests")
def list_tests(
    db: Annotated[Session, Depends(get_db)],
    request_id: int | None = None,
    status_filter: Annotated[TestStatus | None, Query(alias="status")] = None,
) -> list[TestCaseOut]:
    return test_cases.to_outs(db, test_cases.list_tests(db, request_id, status_filter))


@router.post("/tests", status_code=status.HTTP_201_CREATED, summary="Create a manual test",
             responses={400: {"model": ErrorResponse, "description": "Credentials inside the test"}, **NOT_FOUND})
def create_test(data: TestCaseCreate, db: Annotated[Session, Depends(get_db)]) -> TestCaseOut:
    return test_cases.to_out(test_cases.create_test(db, data))


@router.post(
    "/tests/generate",
    status_code=status.HTTP_201_CREATED,
    summary="Generate tests with AI (saved as pending)",
    responses={
        404: {"model": ErrorResponse, "description": "No history entry with this id"},
        429: {"model": ErrorResponse, "description": "AI rate limit or daily quota reached"},
        502: {"model": ErrorResponse, "description": "The AI's answer was invalid and was discarded"},
        503: {"model": ErrorResponse, "description": "AI not configured or unavailable"},
        504: {"model": ErrorResponse, "description": "The AI didn't answer in time"},
    },
)
async def generate_tests(
    body: GenerateTestsRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[CachedProvider, Depends(get_ai_provider)],
) -> GenerateTestsOut:
    return await test_generation.generate_tests(body, db, provider, settings)


@router.post(
    "/tests/run",
    summary="Run approved tests",
    responses={
        400: {"model": ErrorResponse, "description": "Too many tests, or write requests not confirmed"},
        404: {"model": ErrorResponse, "description": "A test id doesn't exist"},
        409: {"model": ErrorResponse, "description": "A test isn't approved"},
    },
)
async def run_tests(
    body: RunTestsRequest,
    db: Annotated[Session, Depends(get_db)],
    executor: Annotated[RequestExecutor, Depends(get_request_executor)],
    limiter: Annotated[RequestLimiter, Depends(get_request_limiter)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RunOut:
    return await test_runner.run_tests(body, db, executor, limiter, settings)


@router.get("/tests/{test_id}", summary="Get one test", responses=NOT_FOUND)
def get_test(test_id: int, db: Annotated[Session, Depends(get_db)]) -> TestCaseOut:
    return test_cases.to_outs(db, [test_cases.get_test(db, test_id)])[0]


@router.patch("/tests/{test_id}", summary="Edit a test", responses=NOT_FOUND)
def update_test(test_id: int, data: TestCaseUpdate, db: Annotated[Session, Depends(get_db)]) -> TestCaseOut:
    return test_cases.to_out(test_cases.update_test(db, test_id, data))


@router.post("/tests/{test_id}/approve", summary="Approve a test",
             responses={400: {"model": ErrorResponse, "description": "Write request not confirmed"}, **NOT_FOUND})
def approve_test(test_id: int, db: Annotated[Session, Depends(get_db)], body: ApproveTestRequest | None = None) -> TestCaseOut:
    confirm = body.confirm_write if body else False
    return test_cases.to_outs(db, [test_cases.set_status(db, test_id, TestStatus.APPROVED, confirm_write=confirm)])[0]


@router.post("/tests/{test_id}/reject", summary="Reject a test", responses=NOT_FOUND)
def reject_test(test_id: int, db: Annotated[Session, Depends(get_db)]) -> TestCaseOut:
    return test_cases.to_out(test_cases.set_status(db, test_id, TestStatus.REJECTED))


@router.delete("/tests/{test_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a test", responses=NOT_FOUND)
def delete_test(test_id: int, db: Annotated[Session, Depends(get_db)]) -> Response:
    test_cases.delete_test(db, test_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/runs/{run_id}", summary="Get the results of a test run", responses=NOT_FOUND)
def get_run(run_id: int, db: Annotated[Session, Depends(get_db)]) -> RunOut:
    return test_runner.get_run(db, run_id)
