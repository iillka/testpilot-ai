from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, BigInteger, Boolean, CheckConstraint, Float, ForeignKey, String, Text
from sqlalchemy.dialects.mysql import CHAR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.columns import CreatedAt, IdPk
from app.models.enums import AnalysisKind, db_enum

if TYPE_CHECKING:
    from app.models.requests import ApiRequest
    from app.models.testing import TestResult


class AiAnalysis(Base):
    __tablename__ = "ai_analyses"
    __table_args__ = (
        CheckConstraint("request_id IS NOT NULL OR test_result_id IS NOT NULL", name="ck_ai_analyses_has_owner"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)", name="ck_ai_analyses_confidence"),
    )

    id: Mapped[IdPk]
    request_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("api_requests.id", ondelete="CASCADE"), index=True)
    test_result_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("test_results.id", ondelete="CASCADE"), index=True)
    kind: Mapped[AnalysisKind] = mapped_column(db_enum(AnalysisKind, "analysis_kind"))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(100))
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)
    summary: Mapped[str] = mapped_column(Text)
    causes: Mapped[list[Any]] = mapped_column(JSON, default=list)
    suggestions: Mapped[list[Any]] = mapped_column(JSON, default=list)
    confidence: Mapped[float | None] = mapped_column(Float)
    input_hash: Mapped[str] = mapped_column(CHAR(64), index=True)
    created_at: Mapped[CreatedAt]

    request: Mapped["ApiRequest | None"] = relationship(back_populates="analyses")
    test_result: Mapped["TestResult | None"] = relationship(back_populates="analyses")
