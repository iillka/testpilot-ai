from typing import Literal

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str = Field(examples=["not_found"], description="Stable machine-readable code.")
    message: str = Field(examples=["Not Found"], description="Human-readable explanation, safe to show.")


class ErrorResponse(BaseModel):
    error: ErrorBody


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"] = "ok"
    version: str = Field(examples=["0.1.0"])
    environment: Literal["development", "test", "production"]
    database: Literal["ok", "unavailable"] = Field(examples=["ok"])
