from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, BigInteger, ForeignKey, Integer, SmallInteger, String
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.columns import CreatedAt, IdPk
from app.models.enums import AuthType, HttpMethod, db_enum

if TYPE_CHECKING:
    from app.models.ai import AiAnalysis
    from app.models.testing import TestCase


class ApiRequest(Base):
    __tablename__ = "api_requests"

    id: Mapped[IdPk]
    method: Mapped[HttpMethod] = mapped_column(db_enum(HttpMethod, "http_method"))
    url: Mapped[str] = mapped_column(String(2048))
    query_params: Mapped[list[Any]] = mapped_column(JSON, default=list)
    headers: Mapped[list[Any]] = mapped_column(JSON, default=list)
    body: Mapped[str | None] = mapped_column(MEDIUMTEXT)
    auth_type: Mapped[AuthType] = mapped_column(db_enum(AuthType, "auth_type"), default=AuthType.NONE)
    created_at: Mapped[CreatedAt] = mapped_column(index=True)

    response: Mapped["ApiResponse | None"] = relationship(back_populates="request", cascade="all, delete-orphan", passive_deletes=True)
    test_cases: Mapped[list["TestCase"]] = relationship(back_populates="request", cascade="all, delete-orphan", passive_deletes=True)
    analyses: Mapped[list["AiAnalysis"]] = relationship(back_populates="request", cascade="all, delete-orphan", passive_deletes=True)


class ApiResponse(Base):
    __tablename__ = "api_responses"

    id: Mapped[IdPk]
    request_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("api_requests.id", ondelete="CASCADE"), unique=True)
    status_code: Mapped[int | None] = mapped_column(SmallInteger)
    headers: Mapped[list[Any]] = mapped_column(JSON, default=list)
    body: Mapped[str | None] = mapped_column(MEDIUMTEXT)
    body_kind: Mapped[str] = mapped_column(String(10), default="empty")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    time_ms: Mapped[int] = mapped_column(Integer, default=0)
    redirects: Mapped[int] = mapped_column(SmallInteger, default=0)
    final_url: Mapped[str | None] = mapped_column(String(2048))
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))

    request: Mapped[ApiRequest] = relationship(back_populates="response")
