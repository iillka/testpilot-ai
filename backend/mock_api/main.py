import asyncio
import json
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Header, Query, Request, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, ValidationError

VALID_TOKEN = "mock-valid-token"
MAX_SLOW_MS = 10_000

Role = Literal["admin", "member", "viewer"]


class NewUser(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    role: Role = "member"


class User(NewUser):
    id: int


def _seed_users() -> list[User]:
    return [
        User(id=1, name="Alex Example", email="alex@example.com", role="admin"),
        User(id=2, name="Sam Sample", email="sam@example.com", role="member"),
        User(id=3, name="Robin Test", email="robin@example.com", role="viewer"),
    ]


def error(status_code: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": code, "message": message}, headers=headers)


SCENARIOS = {
    "GET /ok": "200 with a tiny JSON body",
    "GET /users": "200 with a list of fictional users",
    "GET /users/{id}": "200 for ids 1–3, 404 for others",
    "POST /users": "201 created; 400 broken JSON; 422 missing or invalid fields; 409 duplicate email",
    "GET /wrong-types": "200, but several fields have the wrong data type",
    "GET /unexpected": "200 with correct types but unexpected values",
    "GET /auth/required": f"401 without a token, 403 with a wrong one, 200 with 'Bearer {VALID_TOKEN}'",
    "GET /error": "500 server error",
    "GET /slow?ms=1500": f"waits ms milliseconds (0–{MAX_SLOW_MS}) before answering",
    "GET /invalid-json": "says application/json, but the body is cut off",
}


def create_mock_app() -> FastAPI:
    app = FastAPI(title="TestPilot mock API", version="1.0.0", description="Predictable scenarios for local testing.")
    users: list[User] = _seed_users()

    @app.get("/")
    def index() -> dict[str, Any]:
        return {"name": "TestPilot mock API", "scenarios": SCENARIOS}

    @app.get("/ok")
    def ok() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/users")
    def list_users() -> list[User]:
        return users

    @app.get("/users/{user_id}", response_model=None)
    def get_user(user_id: int) -> User | JSONResponse:
        for user in users:
            if user.id == user_id:
                return user
        return error(404, "not_found", f"No user with id {user_id}.")

    @app.post("/users", status_code=status.HTTP_201_CREATED, response_model=None)
    async def create_user(request: Request) -> User | JSONResponse:
        try:
            payload = json.loads(await request.body() or b"null")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return error(400, "invalid_json", "The request body is not valid JSON.")
        if not isinstance(payload, dict):
            return error(400, "invalid_body", "The request body must be a JSON object.")
        try:
            new = NewUser.model_validate(payload)
        except ValidationError as exc:
            fields = [{"field": ".".join(str(p) for p in e["loc"]), "problem": e["msg"]} for e in exc.errors()]
            return JSONResponse(status_code=422, content={"error": "validation_failed", "fields": fields})
        if any(u.email.lower() == new.email.lower() for u in users):
            return error(409, "duplicate_email", "A user with this email already exists.")
        user = User(id=max((u.id for u in users), default=0) + 1, **new.model_dump())
        users.append(user)
        return user

    @app.get("/wrong-types")
    def wrong_types() -> dict[str, Any]:
        return {"id": "42", "name": 12345, "email": None, "role": ["admin"], "active": "yes", "created_at": 1732875600}

    @app.get("/unexpected")
    def unexpected() -> dict[str, Any]:
        return {"id": -1, "name": "", "email": "not-an-email", "role": "superuser", "age": -5,
                "status": "unknown", "created_at": "2099-01-01T00:00:00Z", "debug_flag": True}

    @app.get("/auth/required", response_model=None)
    def auth_required(authorization: Annotated[str | None, Header()] = None) -> dict[str, str] | JSONResponse:
        if not authorization:
            return error(401, "unauthorized", "Missing Authorization header.", headers={"WWW-Authenticate": "Bearer"})
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or token != VALID_TOKEN:
            return error(403, "forbidden", "The token is not allowed to access this resource.")
        return {"status": "ok", "access": "granted"}

    @app.get("/error")
    def server_error() -> JSONResponse:
        return error(500, "internal_error", "Simulated server failure.")

    @app.get("/slow")
    async def slow(ms: Annotated[int, Query(ge=0, le=MAX_SLOW_MS)] = 1500) -> dict[str, int]:
        await asyncio.sleep(ms / 1000)
        return {"waited_ms": ms}

    @app.get("/invalid-json")
    def invalid_json() -> Response:
        return Response(content='{"id": 1, "name": "broken", "tags": ["a", ', media_type="application/json")

    return app
