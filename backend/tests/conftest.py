from collections.abc import Callable, Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.db import get_engine
from app.main import create_app

FRONTEND = "http://127.0.0.1:5173"
LOCAL_API = "http://127.0.0.1:8000"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"app_env": "test", "frontend_origin": FRONTEND, "mysql_password": SecretStr("test-only-password")}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg, arg-type]


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    from google import genai

    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("A test tried to create a real Gemini client. Inject a fake client instead.")

    monkeypatch.setattr(genai, "Client", refuse)


@pytest.fixture
def settings() -> Settings:
    return make_settings()


def build_app(settings: Settings) -> FastAPI:
    app = create_app(settings)
    memory_db = create_engine("sqlite://", poolclass=StaticPool)
    app.dependency_overrides[get_engine] = lambda: memory_db
    return app


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return build_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def client_for() -> Callable[..., TestClient]:
    return lambda **overrides: TestClient(build_app(make_settings(**overrides)), base_url=LOCAL_API, raise_server_exceptions=False)
