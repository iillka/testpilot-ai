import json
import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import parse_qsl, quote, urlsplit, urlunsplit

REDACTED = "[REDACTED]"

SENSITIVE_HEADERS = frozenset({
    "authorization", "proxy-authorization", "cookie", "set-cookie", "x-api-key", "api-key", "apikey",
    "x-auth-token", "x-access-token", "x-csrf-token", "x-xsrf-token", "x-amz-security-token",
})
SENSITIVE_PARAM_NAMES = frozenset({"key", "sig", "signature", "code", "auth", "jwt", "session", "sid", "state"})
SENSITIVE_FIELD_NAMES = frozenset({"pwd", "pass", "pin", "otp", "cvv", "cvc", "ssn", "iban", "jwt"})
SENSITIVE_NAME_PARTS = (
    "password", "passwd", "secret", "token", "apikey", "privatekey", "credential", "authorization",
    "cookie", "sessionid", "accesskey", "clientsecret", "cardnumber", "creditcard", "securitycode",
)

SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\b(?:Bearer|Basic|Token)\s+[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE),
    re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
]


def _compact(name: str) -> str:
    return re.sub(r"[-_.\s]", "", name).lower()


def is_sensitive_name(name: str, extra: Iterable[str] = (), *, short_param_names: bool = True) -> bool:
    lowered = name.strip().lower()
    if lowered in SENSITIVE_HEADERS or lowered in SENSITIVE_FIELD_NAMES:
        return True
    if short_param_names and lowered in SENSITIVE_PARAM_NAMES:
        return True
    if lowered in {e.strip().lower() for e in extra}:
        return True
    compact = _compact(name)
    return any(part in compact for part in SENSITIVE_NAME_PARTS)


def redact_text(text: str) -> str:
    for pattern in SECRET_PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def redact_pairs(pairs: Iterable[tuple[str, str]], extra_names: Iterable[str] = ()) -> list[tuple[str, str]]:
    extra = list(extra_names)
    return [(name, REDACTED if is_sensitive_name(name, extra) else redact_text(value)) for name, value in pairs]


def redact_json(value: Any, extra_names: Iterable[str] = ()) -> Any:
    extra = list(extra_names)
    if isinstance(value, dict):
        return {
            k: (REDACTED if is_sensitive_name(str(k), extra, short_param_names=False) else redact_json(v, extra))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_json(item, extra) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def redact_url(url: str, extra_names: Iterable[str] = ()) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return redact_text(url)
    netloc = parts.netloc.rsplit("@", 1)[-1]
    if parts.query:
        pairs = redact_pairs(parse_qsl(parts.query, keep_blank_values=True), extra_names)
        query = "&".join(f"{quote(k, safe='')}={quote(v, safe='[],')}" for k, v in pairs)
    else:
        query = ""
    return urlunsplit((parts.scheme, netloc, parts.path, query, ""))


def truncate(text: str, max_bytes: int) -> str:
    data = text.encode("utf-8")
    if len(data) <= max_bytes:
        return text
    kept = data[:max_bytes].decode("utf-8", errors="ignore")
    return f"{kept}\n…[truncated {len(data) - len(kept.encode('utf-8')):,} bytes]"


def redact_body(body: str | None, max_bytes: int, extra_names: Iterable[str] = ()) -> str | None:
    if body is None or body == "":
        return body
    try:
        parsed = json.loads(body)
    except ValueError:
        cleaned = redact_text(body)
    else:
        cleaned = json.dumps(redact_json(parsed, extra_names), ensure_ascii=False)
    return truncate(cleaned, max_bytes)
