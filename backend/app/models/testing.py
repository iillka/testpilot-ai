from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, BigInteger, Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.columns import Timestamp, CreatedAt, IdPk, UpdatedAt
from app.models.enums import ExecutionMode, TestCategory, TestSource, TestStatus, db_enum

if TYPE_CHECKING:
    from app.models.ai import AiAnalysis
    from app.models.requests import ApiRequest


class TestCase(Base):
    __tablename__ = "test_cases"
    __test__ = False

    id: Mapped[IdPk]
    request_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("api_requests.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[TestCategory] = mapped_column(db_enum(TestCategory, "test_category"), default=TestCategory.NORMAL)
    source: Mapped[TestSource] = mapped_column(db_enum(TestSource, "test_source"))
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[TestStatus] = mapped_column(db_enum(TestStatus, "test_status"), default=TestStatus.PENDING)
    execution_mode: Mapped[ExecutionMode] = mapped_column(db_enum(ExecutionMode, "execution_mode"),
                                                          default=ExecutionMode.VALIDATES_EXISTING_RESPONSE)
    request_override: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    assertions: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]

    request: Mapped["ApiRequest"] = relationship(back_populates="test_cases")
    results: Mapped[list["TestResult"]] = relationship(back_populates="test_case", cascade="all, delete-orphan", passive_deletes=True)


class TestRun(Base):
    __tablename__ = "test_runs"
    __test__ = False

    id: Mapped[IdPk]
    started_at: Mapped[CreatedAt] = mapped_column(index=True)
    finished_at: Mapped[datetime | None] = mapped_column(Timestamp)
    total: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)

    results: Mapped[list["TestResult"]] = relationship(back_populates="run", cascade="all, delete-orphan", passive_deletes=True)


class TestResult(Base):
    __tablename__ = "test_results"
    __test__ = False

    id: Mapped[IdPk]
    run_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("test_runs.id", ondelete="CASCADE"), index=True)
    test_case_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("test_cases.id", ondelete="CASCADE"), index=True)
    passed: Mapped[bool] = mapped_column(Boolean)
    expected: Mapped[Any] = mapped_column(JSON)
    actual: Mapped[Any] = mapped_column(JSON)
    time_ms: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(String(500))

    run: Mapped[TestRun] = relationship(back_populates="results")
    test_case: Mapped[TestCase] = relationship(back_populates="results")
    analyses: Mapped[list["AiAnalysis"]] = relationship(back_populates="test_result", cascade="all, delete-orphan", passive_deletes=True)
