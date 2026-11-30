import hashlib
import ipaddress
import json
import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from app.ai.base import FailedRule, SanitisedExchange, SanitisedFailure
from app.services.redaction import is_sensitive_name, redact_text
from app.services.test_engine import AssertionOutcome, json_type

MAX_DEPTH = 6
MAX_LIST_ITEMS = 3
MAX_KEYS = 30
MAX_TEXT = 300


PERSONAL_NAME_PARTS: list[tuple[str, str]] = [
    ("email", "email"), ("mail", "email"),
    ("phone", "phone"), ("mobile", "phone"), ("msisdn", "phone"), ("fax", "phone"),
    ("firstname", "name"), ("lastname", "name"), ("fullname", "name"), ("surname", "name"), ("givenname", "name"),
    ("familyname", "name"), ("displayname", "name"), ("nickname", "name"), ("username", "name"), ("login", "name"),
    ("middlename", "name"), ("maidenname", "name"),
    ("address", "address"), ("street", "address"), ("postcode", "address"), ("postal", "address"), ("zip", "address"),
    ("city", "location"), ("latitude", "location"), ("longitude", "location"), ("geo", "location"), ("coordinates", "location"),
    ("birth", "date_of_birth"), ("dob", "date_of_birth"),
    ("ssn", "id_number"), ("passport", "id_number"), ("nationalid", "id_number"), ("taxid", "id_number"),
    ("idnumber", "id_number"), ("documentnumber", "id_number"), ("license", "id_number"), ("socialsecurity", "id_number"),
    ("iban", "payment"), ("card", "payment"), ("accountnumber", "payment"), ("routing", "payment"), ("bic", "payment"),
    ("swift", "payment"), ("cvv", "payment"), ("ipaddress", "ip"), ("useragent", "device"), ("deviceid", "device"),
    ("avatar", "image"), ("photo", "image"), ("picture", "image"),
]
PERSONAL_EXACT: dict[str, str] = {
    "name": "name", "user": "name", "author": "name", "owner": "name", "tel": "phone", "ip": "ip",
    "lat": "location", "lng": "location", "lon": "location", "age": "age", "gender": "gender", "sex": "gender",
}
_ID_NAME = re.compile(r"^(id|uuid|guid)$|(_id|Id|ID|_uuid|Uuid)$")


def _compact(name: str) -> str:
    return re.sub(r"[-_.\s]", "", name).lower()


def personal_kind(name: str) -> str | None:
    compact = _compact(name)
    if compact in PERSONAL_EXACT:
        return PERSONAL_EXACT[compact]
    for part, kind in PERSONAL_NAME_PARTS:
        if part in compact:
            return kind
    if _ID_NAME.search(name.strip()):
        return "id"
    return None


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<![\w])\+?\(?\d[\d\s().-]{6,18}\d(?![\w])")
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
IPV6 = re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{1,4}\b")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
URL = re.compile(r"\bhttps?://\S+", re.IGNORECASE)
UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$")
CODE_WORD = re.compile(r"^(?:[a-z][a-z0-9_.-]{0,30}|[A-Z][A-Z0-9_]{0,30})$")


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


def _luhn_ok(digits: str) -> bool:
    total, double = 0, False
    for ch in reversed(digits):
        n = int(ch)
        if double:
            n = n * 2 - 9 if n * 2 > 9 else n * 2
        total += n
        double = not double
    return total % 10 == 0


def sanitize_text(text: str, limit: int = MAX_TEXT) -> str:
    text = redact_text(text)
    text = URL.sub("<url>", text)
    text = EMAIL.sub("<email>", text)
    text = IBAN.sub("<iban>", text)
    text = CARD.sub(lambda m: "<card>" if _luhn_ok(re.sub(r"\D", "", m.group())) else m.group(), text)
    text = IPV6.sub("<ip>", text)
    text = IPV4.sub("<ip>", text)
    text = PHONE.sub("<phone>", text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def classify_string(value: str) -> str:
    stripped = value.strip()
    if stripped == "":
        return value
    if DATE.match(stripped):
        return value
    if EMAIL.fullmatch(stripped):
        return "<email>"
    if URL.fullmatch(stripped):
        return "<url>"
    if UUID.match(stripped):
        return "<uuid>"
    if _is_ip(stripped):
        return "<ip>"
    if IBAN.fullmatch(stripped.replace(" ", "")):
        return "<iban>"
    digits = re.sub(r"\D", "", stripped)
    if CARD.fullmatch(stripped) and _luhn_ok(digits):
        return "<card>"
    if PHONE.fullmatch(stripped) and len(digits) >= 7:
        return "<phone>"
    if redact_text(stripped) != stripped:
        return "<secret>"
    if CODE_WORD.match(stripped):
        return value
    return f"<string: {len(value)} chars>"


def _placeholder(kind: str, value: Any) -> str:
    return f"<{kind}:{json_type(value)}>"


def sanitize_value(value: Any, notes: set[str], key: str | None = None, depth: int = 0) -> Any:
    if key is not None:
        if is_sensitive_name(key, short_param_names=False):
            notes.add("secret fields were removed")
            return "<secret>"
        kind = personal_kind(key)
        if kind is not None:
            notes.add("personal fields were replaced by placeholders")
            return _placeholder(kind, value)
    if depth >= MAX_DEPTH:
        notes.add(f"data nested deeper than {MAX_DEPTH} levels was cut")
        return f"<{json_type(value)}>"
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for i, (k, v) in enumerate(value.items()):
            if i >= MAX_KEYS:
                notes.add(f"objects were cut to {MAX_KEYS} fields")
                out["<more fields>"] = len(value) - MAX_KEYS
                break
            safe_key = k if CODE_WORD.match(str(k)) or re.match(r"^[A-Za-z][A-Za-z0-9 _.-]{0,40}$", str(k)) else classify_string(str(k))
            out[safe_key] = sanitize_value(v, notes, str(k), depth + 1)
        return out
    if isinstance(value, list):
        items = [sanitize_value(v, notes, None, depth + 1) for v in value[:MAX_LIST_ITEMS]]
        if len(value) > MAX_LIST_ITEMS:
            notes.add(f"lists were cut to {MAX_LIST_ITEMS} items")
            items.append(f"<{len(value) - MAX_LIST_ITEMS} more items>")
        return items
    if isinstance(value, str):
        cleaned = classify_string(value)
        if cleaned != value:
            notes.add("text values that could be personal were replaced by placeholders")
        return cleaned
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int | float):
        if len(str(abs(int(value)))) >= 9:
            notes.add("long numbers were replaced by placeholders")
            return _placeholder("number", value)
        return value
    return f"<{type(value).__name__}>"


def shape_of(value: Any, depth: int = 0) -> Any:
    if depth >= MAX_DEPTH:
        return json_type(value)
    if isinstance(value, dict):
        return {(k if CODE_WORD.match(str(k)) or re.match(r"^[A-Za-z][A-Za-z0-9 _.-]{0,40}$", str(k)) else "<key>"): shape_of(v, depth + 1)
                for k, v in list(value.items())[:MAX_KEYS]}
    if isinstance(value, list):
        return [shape_of(value[0], depth + 1), f"<{len(value)} items>"] if value else []
    return json_type(value)


SAFE_HEADER_VALUES = frozenset({
    "content-type", "content-length", "content-encoding", "cache-control", "allow", "retry-after", "accept",
    "vary", "x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-reset", "access-control-allow-origin",
})
ID_SEGMENT = re.compile(r"^\d+$")
TOKEN_SEGMENT = re.compile(r"^[A-Za-z0-9_-]{20,}$")


def sanitize_url(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<url>"
    host = parts.hostname or ""
    if _is_ip(host):
        host = "<ip>"
    segments = []
    for segment in parts.path.split("/"):
        if segment == "":
            segments.append(segment)
        elif ID_SEGMENT.match(segment):
            segments.append("{id}")
        elif UUID.match(segment):
            segments.append("{uuid}")
        elif EMAIL.fullmatch(segment):
            segments.append("{email}")
        elif TOKEN_SEGMENT.match(segment) and not CODE_WORD.match(segment):
            segments.append("{token}")
        elif CODE_WORD.match(segment) or re.match(r"^[A-Za-z][A-Za-z0-9_.-]{0,40}$", segment):
            segments.append(segment)
        else:
            segments.append("{value}")
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{host}{port}{'/'.join(segments)}"


def sanitize_headers(headers: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    out = []
    for name, value in headers:
        lowered = name.lower()
        if is_sensitive_name(name):
            out.append((lowered, "<secret>"))
        elif lowered in SAFE_HEADER_VALUES or lowered.startswith("x-ratelimit"):
            out.append((lowered, sanitize_text(value, 120)))
        else:
            out.append((lowered, "<value>"))
    return out


def _sanitize_body(kind: str, body_json: Any, body_text: str | None, include_bodies: bool, notes: set[str], what: str) -> Any:
    if kind == "empty":
        return None
    if kind == "json":
        if include_bodies:
            return sanitize_value(body_json, notes)
        notes.add(f"{what} body sent as shape only (response sharing is off)")
        return shape_of(body_json)
    size = len(body_text or "")
    notes.add(f"{what} {kind} body described, not sent")
    return f"<{kind} body: {size} chars>" if kind == "text" else f"<{kind} body>"


def _parse_body(body: str | None) -> tuple[str, Any, str | None]:
    if not body:
        return "empty", None, None
    try:
        return "json", json.loads(body), None
    except ValueError:
        return "text", None, body


def sanitise_exchange(
    *,
    method: str,
    url: str,
    query_params: Iterable[tuple[str, str]] = (),
    request_headers: Iterable[tuple[str, str]] = (),
    request_body: str | None = None,
    status: int | None,
    response_headers: Iterable[tuple[str, str]] = (),
    response_body_kind: str = "empty",
    response_body_json: Any = None,
    response_body_text: str | None = None,
    time_ms: int | None = None,
    error_code: str | None = None,
    include_bodies: bool = True,
    max_chars: int = 8000,
) -> SanitisedExchange:
    notes: set[str] = set()
    url_names = [k for k, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)] if "?" in url else []
    names = list(dict.fromkeys([*url_names, *(k for k, _ in query_params if k)]))
    query_names = ["<secret>" if is_sensitive_name(n) else n if CODE_WORD.match(n) or re.match(r"^[A-Za-z][A-Za-z0-9_.-]{0,40}$", n) else "<name>"
                   for n in names]
    req_kind, req_json, req_text = _parse_body(request_body)

    exchange = SanitisedExchange(
        method=method.upper(),
        url=sanitize_url(url),
        query_param_names=query_names,
        request_headers=sanitize_headers(request_headers),
        request_body=_sanitize_body(req_kind, req_json, req_text, include_bodies, notes, "request"),
        status=status,
        response_headers=sanitize_headers(response_headers),
        response_body=_sanitize_body(response_body_kind, response_body_json, response_body_text, include_bodies, notes, "response"),
        body_included=include_bodies,
        time_ms=time_ms,
        error_code=error_code,
        notes=sorted(notes),
    )
    return _fit(exchange, response_body_kind, response_body_json, req_kind, req_json, max_chars)


def _fit(exchange: SanitisedExchange, resp_kind: str, resp_json: Any, req_kind: str, req_json: Any, max_chars: int) -> SanitisedExchange:
    if len(exchange.model_dump_json()) <= max_chars:
        return exchange
    notes = set(exchange.notes) | {f"bodies were shortened to fit the {max_chars}-character limit"}
    smaller = exchange.model_copy(update={
        "response_body": shape_of(resp_json) if resp_kind == "json" else exchange.response_body,
        "request_body": shape_of(req_json) if req_kind == "json" else exchange.request_body,
        "notes": sorted(notes),
    })
    if len(smaller.model_dump_json()) <= max_chars:
        return smaller
    return smaller.model_copy(update={"response_body": "<too large to send>", "request_body": "<too large to send>",
                                      "response_headers": smaller.response_headers[:20]})


def sanitise_failure(exchange: SanitisedExchange, test_name: str, outcomes: Iterable[AssertionOutcome]) -> SanitisedFailure:
    return SanitisedFailure(
        exchange=exchange,
        test_name=sanitize_text(test_name, 200),
        failed_rules=[FailedRule(rule=sanitize_text(o.rule, 200), actual=sanitize_text(o.actual, 200), message=sanitize_text(o.message))
                      for o in outcomes if not o.passed][:20],
    )


def input_hash(payload: SanitisedExchange | SanitisedFailure, purpose: str) -> str:
    canonical = json.dumps({"purpose": purpose, "input": payload.model_dump(mode="json")}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
