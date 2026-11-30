from urllib.parse import urlsplit

from app.config import Settings

DEFAULT_PORTS = {"http": 80, "https": 443}


def _origin(url: str) -> tuple[str, str, int] | None:
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if scheme not in DEFAULT_PORTS or not host:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    return scheme, host, port if port is not None else DEFAULT_PORTS[scheme]


def is_dev_allowlisted(url: str, settings: Settings) -> bool:
    if settings.app_env != "development":
        return False
    target = _origin(url)
    mock = _origin(str(settings.mock_api_url))
    return target is not None and target == mock
