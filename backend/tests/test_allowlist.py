import pytest
from pydantic import ValidationError

from app.services.allowlist import is_dev_allowlisted
from tests.conftest import make_settings

DEV = make_settings(app_env="development", mock_api_url="http://127.0.0.1:8001")


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8001/ok",
        "http://127.0.0.1:8001",
        "HTTP://127.0.0.1:8001/users/1?x=1#frag",
        "  http://127.0.0.1:8001/slow?ms=10  ",
    ],
)
def test_the_mock_api_is_allowed_in_development(url: str) -> None:
    assert is_dev_allowlisted(url, DEV) is True


@pytest.mark.parametrize("env", ["test", "production"])
def test_nothing_is_allowlisted_outside_development(env: str) -> None:
    settings = make_settings(app_env=env, mock_api_url="http://127.0.0.1:8001")
    assert is_dev_allowlisted("http://127.0.0.1:8001/ok", settings) is False


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8000/api/v1/health",
        "http://127.0.0.1/ok",
        "https://127.0.0.1:8001/ok",
        "http://localhost:8001/ok",
        "http://127.0.0.2:8001/ok",
        "http://127.0.0.1.evil.example:8001/ok",
        "http://127.0.0.1:8001@evil.example/ok",
        "http://user:pass@127.0.0.1:8001/ok",
        "http://127.0.0.1:99999/ok",
        "ftp://127.0.0.1:8001/ok",
        "//127.0.0.1:8001/ok",
        "127.0.0.1:8001/ok",
        "",
        "http://[::1]:8001/ok",
        "http://169.254.169.254/latest/meta-data/",
    ],
)
def test_everything_else_is_not_allowlisted(url: str) -> None:
    assert is_dev_allowlisted(url, DEV) is False


def test_a_localhost_mock_url_matches_only_localhost() -> None:
    settings = make_settings(app_env="development", mock_api_url="http://localhost:8001")
    assert is_dev_allowlisted("http://localhost:8001/ok", settings) is True
    assert is_dev_allowlisted("http://127.0.0.1:8001/ok", settings) is False


@pytest.mark.parametrize("url", ["http://127.0.0.1:8001", "http://localhost:8001", "http://[::1]:8001"])
def test_mock_api_url_may_point_to_this_computer(url: str) -> None:
    make_settings(mock_api_url=url)


@pytest.mark.parametrize("url", ["http://10.0.0.5:8001", "http://192.168.1.10:8001", "http://example.com", "http://169.254.169.254"])
def test_mock_api_url_must_not_point_elsewhere(url: str) -> None:
    with pytest.raises(ValidationError, match="MOCK_API_URL must point to this computer"):
        make_settings(mock_api_url=url)
