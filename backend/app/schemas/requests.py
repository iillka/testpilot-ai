import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, SecretStr, field_validator

from app.schemas.common import ErrorBody

HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
WRITE_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})

HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
FORBIDDEN_HEADERS = frozenset({
    "host", "content-length", "transfer-encoding", "connection", "upgrade", "te", "trailer",
    "keep-alive", "proxy-authorization", "proxy-connection", "expect",
})


class KeyValueIn(BaseModel):
    enabled: bool = True
    key: str = Field(max_length=256)
    value: str = Field(default="", max_length=8192)


class HeaderIn(KeyValueIn):
    @field_validator("key")
    @classmethod
    def valid_name(cls, key: str) -> str:
        key = key.strip()
        if key and not HEADER_NAME.match(key):
            raise ValueError("header names may only contain letters, digits and - _ . ! # $ % & ' * + ^ ` | ~")
        if key.lower() in FORBIDDEN_HEADERS:
            raise ValueError(f"the {key} header is set by TestPilot and can't be changed")
        return key

    @field_validator("value")
    @classmethod
    def single_line(cls, value: str) -> str:
        if "\r" in value or "\n" in value or "\0" in value:
            raise ValueError("header values must be a single line")
        return value


class NoAuth(BaseModel):
    type: Literal["none"] = "none"


class BearerAuth(BaseModel):
    type: Literal["bearer"]
    token: SecretStr = Field(min_length=1)
    prefix: str = Field(default="Bearer", max_length=50, pattern=r"^[A-Za-z0-9._-]*$")


class ApiKeyAuth(BaseModel):
    type: Literal["api_key"]
    header_name: str = Field(default="X-API-Key", pattern=HEADER_NAME.pattern, max_length=256)
    value: SecretStr = Field(min_length=1)


class BasicAuth(BaseModel):
    type: Literal["basic"]
    username: str = Field(max_length=256)
    password: SecretStr


Auth = Annotated[NoAuth | BearerAuth | ApiKeyAuth | BasicAuth, Field(discriminator="type")]


class ExecuteRequest(BaseModel):
    method: HttpMethod
    url: str = Field(min_length=1, max_length=2048)
    query_params: list[KeyValueIn] = Field(default_factory=list, max_length=50)
    headers: list[HeaderIn] = Field(default_factory=list, max_length=50)
    body: str | None = None
    auth: Auth = Field(default_factory=NoAuth)
    confirm_write: bool = False


class ResponseData(BaseModel):
    status: int
    headers: list[tuple[str, str]]
    body_kind: Literal["json", "text", "binary", "empty"]
    body_json: Any = None
    body_text: str | None = None
    size_bytes: int


class ExecuteResponse(BaseModel):
    response: ResponseData | None = None
    error: ErrorBody | None = None
    time_ms: int
    redirects: int = 0
    final_url: str
    history_id: int | None = None
