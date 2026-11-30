from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import ENV_FILE, PROJECT_ROOT, Settings
from tests.conftest import make_settings


def write_env(tmp_path: Path, text: str) -> Path:
    env = tmp_path / ".env"
    env.write_text(text, encoding="utf-8")
    return env


def test_reads_values_from_an_env_file_and_ignores_unknown_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("APP_ENV", "MYSQL_PASSWORD", "MYSQL_ROOT_PASSWORD", "GEMINI_API_KEY", "MAX_TESTS_PER_RUN"):
        monkeypatch.delenv(name, raising=False)
    env = write_env(tmp_path, "APP_ENV=development\nMYSQL_PASSWORD=app-pass\nMYSQL_ROOT_PASSWORD=root-pass\nMAX_TESTS_PER_RUN=20\nGEMINI_API_KEY=\n")
    settings = Settings(_env_file=env)  # type: ignore[call-arg]
    assert settings.app_env == "development"
    assert settings.mysql_password.get_secret_value() == "app-pass"
    assert settings.max_tests_per_run == 20
    assert "root-pass" not in repr(settings.model_dump())
    assert settings.gemini_api_key is None
    assert settings.gemini_key_configured is False


def test_secrets_are_masked_when_printed() -> None:
    settings = make_settings(gemini_api_key="AIza-test-key-123")
    assert settings.gemini_key_configured is True
    text = repr(settings) + str(settings)
    assert "test-only-password" not in text
    assert "AIza-test-key-123" not in text


def test_missing_database_password_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MYSQL_PASSWORD", raising=False)
    with pytest.raises(ValidationError, match="mysql_password"):
        Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("app_env", "staging"),
        ("ai_provider", "openai"),
        ("frontend_origin", "not-a-url"),
        ("mysql_port", 0),
        ("max_tests_per_run", 0),
        ("request_timeout_seconds", -1),
    ],
)
def test_invalid_values_are_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        make_settings(**{field: value})


def test_env_file_is_the_project_root_one() -> None:
    assert ENV_FILE == PROJECT_ROOT / ".env"
    assert (PROJECT_ROOT / "docker-compose.yml").exists()


def test_docs_flag_follows_the_environment() -> None:
    assert make_settings(app_env="development").docs_enabled is True
    assert make_settings(app_env="production").docs_enabled is False
