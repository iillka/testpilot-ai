import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Connection, Engine, inspect, select, text
from sqlalchemy.exc import IntegrityError, OperationalError, StatementError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base, database_url, make_engine
from app.models import AiAnalysis, ApiRequest, ApiResponse, AppSetting, TestCase, TestResult, TestRun
from app.models.enums import AnalysisKind, AuthType, HttpMethod, TestSource, TestStatus

BACKEND = Path(__file__).resolve().parents[1]
TABLES = {"api_requests", "api_responses", "test_cases", "test_runs", "test_results", "ai_analyses", "app_settings"}


def alembic_config(connection: Connection) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.attributes["connection"] = connection
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    settings = get_settings()
    test_engine = make_engine(database_url(settings, test=True))
    try:
        with test_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        pytest.skip("MySQL test database not reachable. Start it with `docker compose up -d`.")
    with test_engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
        command.upgrade(alembic_config(connection), "head")
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    outer = connection.begin()
    with Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as db:
        yield db
    outer.rollback()
    connection.close()


def make_request(db: Session, **fields: object) -> ApiRequest:
    request = ApiRequest(**({"method": HttpMethod.GET, "url": "https://api.example.com/users/1"} | fields))
    db.add(request)
    db.flush()
    return request


def make_case(db: Session, request: ApiRequest) -> TestCase:
    case = TestCase(request=request, name="Returns 200", source=TestSource.AI, assertions=[{"type": "status_code", "operator": "equals", "expected": 200}])
    db.add(case)
    db.flush()
    return case


def test_migration_creates_exactly_the_planned_tables(engine: Engine) -> None:
    assert set(inspect(engine).get_table_names()) == TABLES | {"alembic_version"}


def test_models_and_migrations_agree(engine: Engine) -> None:
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata)
    assert diff == []


def test_tables_use_utf8mb4(engine: Engine) -> None:
    with engine.connect() as connection:
        collations = connection.execute(text(
            "SELECT DISTINCT table_collation FROM information_schema.tables WHERE table_schema = DATABASE()"
        )).scalars().all()
    assert collations and all(c.startswith("utf8mb4") for c in collations)


def test_sessions_use_utc(session: Session) -> None:
    assert session.execute(text("SELECT @@session.time_zone")).scalar_one() == "+00:00"


def test_downgrade_and_upgrade_again(engine: Engine) -> None:
    with engine.begin() as connection:
        command.downgrade(alembic_config(connection), "base")
    assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    with engine.begin() as connection:
        command.upgrade(alembic_config(connection), "head")
    assert set(inspect(engine).get_table_names()) == TABLES | {"alembic_version"}


def test_request_and_response_round_trip(session: Session) -> None:
    big_body = "ü" * 100_000
    request = make_request(session, method=HttpMethod.POST, auth_type=AuthType.BEARER,
                           headers=[["Accept", "application/json"]], query_params=[["q", "café ☕"]], body=big_body)
    session.add(ApiResponse(request=request, status_code=201, headers=[["content-type", "application/json"]],
                            body='{"ok": true}', body_kind="json", size_bytes=12, time_ms=184, final_url=request.url))
    session.commit()
    session.expire_all()

    loaded = session.scalars(select(ApiRequest).where(ApiRequest.id == request.id)).one()
    assert loaded.method is HttpMethod.POST
    assert loaded.auth_type is AuthType.BEARER
    assert loaded.query_params == [["q", "café ☕"]]
    assert loaded.body == big_body
    assert loaded.response is not None
    assert loaded.response.status_code == 201
    assert loaded.response.time_ms == 184


def test_defaults_and_server_timestamps(session: Session) -> None:
    before = datetime.now(UTC).replace(tzinfo=None)
    request = make_request(session)
    session.refresh(request)
    assert request.auth_type is AuthType.NONE
    assert request.headers == [] and request.query_params == []
    assert abs((request.created_at - before).total_seconds()) < 120


def test_failed_request_has_a_response_without_status(session: Session) -> None:
    request = make_request(session)
    session.add(ApiResponse(request=request, status_code=None, error_code="timeout", error_message="No complete response within 15 s."))
    session.flush()
    assert request.response.status_code is None


def test_test_case_defaults_are_pending_and_not_mock(session: Session) -> None:
    case = make_case(session, make_request(session))
    session.refresh(case)
    assert case.status is TestStatus.PENDING
    assert case.is_mock is False
    assert case.execution_mode.value == "validates_existing_response"
    assert case.assertions[0]["expected"] == 200


def test_updated_at_changes_on_update(session: Session) -> None:
    case = make_case(session, make_request(session))
    session.refresh(case)
    first = case.updated_at
    time.sleep(0.01)
    case.status = TestStatus.APPROVED
    session.flush()
    session.refresh(case)
    assert case.updated_at > first


def test_app_settings_store_json(session: Session) -> None:
    session.add(AppSetting(key="send_response_bodies", value={"enabled": False}))
    session.commit()
    session.expire_all()
    assert session.get(AppSetting, "send_response_bodies").value == {"enabled": False}


def test_only_one_response_per_request(session: Session) -> None:
    request = make_request(session)
    session.add(ApiResponse(request_id=request.id, status_code=200))
    session.flush()
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add(ApiResponse(request_id=request.id, status_code=500))
        session.flush()


def test_children_need_an_existing_parent(session: Session) -> None:
    with pytest.raises(IntegrityError), session.begin_nested():
        session.add(TestCase(request_id=999_999_999, name="orphan", source=TestSource.MANUAL))
        session.flush()


def test_analysis_must_belong_to_a_request_or_result(session: Session) -> None:
    with pytest.raises((IntegrityError, OperationalError)), session.begin_nested():
        session.add(AiAnalysis(kind=AnalysisKind.FAILURE_ANALYSIS, provider="mock", model="mock", is_mock=True,
                               summary="x", input_hash="0" * 64))
        session.flush()


def test_analysis_confidence_must_be_between_0_and_1(session: Session) -> None:
    request = make_request(session)
    with pytest.raises((IntegrityError, OperationalError)), session.begin_nested():
        session.add(AiAnalysis(request_id=request.id, kind=AnalysisKind.RESPONSE_ANALYSIS, provider="gemini",
                               model="gemini-3.5-flash-lite", summary="x", confidence=1.5, input_hash="0" * 64))
        session.flush()


def test_unknown_enum_values_are_rejected(session: Session) -> None:
    with pytest.raises((StatementError, LookupError)), session.begin_nested():
        session.execute(ApiRequest.__table__.insert().values(method="TRACE", url="https://x.example", query_params=[], headers=[], auth_type="none"))


def test_deleting_a_request_deletes_everything_that_belongs_to_it(session: Session) -> None:
    request = make_request(session)
    session.add(ApiResponse(request=request, status_code=200))
    case = make_case(session, request)
    run = TestRun(total=1, passed=0, failed=1)
    session.add(run)
    session.flush()
    result = TestResult(run=run, test_case=case, passed=False, expected={"status": 404}, actual={"status": 500})
    session.add(result)
    session.flush()
    session.add_all([
        AiAnalysis(request_id=request.id, kind=AnalysisKind.TEST_GENERATION, provider="mock", model="mock", is_mock=True, summary="s", input_hash="a" * 64),
        AiAnalysis(test_result_id=result.id, kind=AnalysisKind.FAILURE_ANALYSIS, provider="mock", model="mock", is_mock=True, summary="s", input_hash="b" * 64),
    ])
    session.commit()

    session.delete(request)
    session.commit()
    session.expire_all()

    assert session.scalars(select(ApiResponse)).all() == []
    assert session.scalars(select(TestCase)).all() == []
    assert session.scalars(select(TestResult)).all() == []
    assert session.scalars(select(AiAnalysis)).all() == []
    assert session.get(TestRun, run.id) is not None


def test_deleting_a_run_deletes_only_its_results(session: Session) -> None:
    case = make_case(session, make_request(session))
    run = TestRun(total=1, passed=1, failed=0)
    session.add(run)
    session.flush()
    session.add(TestResult(run=run, test_case=case, passed=True, expected={"status": 200}, actual={"status": 200}))
    session.commit()

    session.execute(text("DELETE FROM test_runs WHERE id = :id"), {"id": run.id})
    session.expire_all()
    assert session.scalars(select(TestResult)).all() == []
    assert session.get(TestCase, case.id) is not None
