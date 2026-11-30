import json

import pytest

from app.ai.sanitizer import (
    classify_string,
    input_hash,
    personal_kind,
    sanitise_exchange,
    sanitise_failure,
    sanitize_headers,
    sanitize_text,
    sanitize_url,
    sanitize_value,
    shape_of,
)
from app.services.test_engine import AssertionOutcome

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"

PERSONAL_AND_SECRET = {
    "email": "alex.example@example.com",
    "name": "Alexandra Exampleton",
    "first_name": "Alexandra",
    "phone": "+994 50 123 45 67",
    "address": {"street": "Nizami küçəsi 10", "zip": "AZ1000", "city": "Baku"},
    "birth_date": "1990-04-12",
    "passport_no": "C12345678",
    "iban": "AZ21NABZ00000000137010001944",
    "card_number": "4111 1111 1111 1111",
    "ip_address": "203.0.113.77",
    "password": "hunter2-P4ss",
    "api_key": "live-key-998877",
    "session": {"token": JWT},
    "user_id": 557711,
    "bio": "Works at Example Corp and loves mountain hiking",
    "contact_note": "call +44 20 7946 0958 or write to second.person@example.org",
    "national_id": "AZE1234567",
    "msisdn": 994501234567,
}
SAFE = {"role": "admin", "status": "active", "created_at": "2025-03-14T09:26:53Z", "count": 3, "score": 9.5,
        "verified": True, "deleted_at": None, "error_code": "USER_NOT_FOUND"}


def _flatten(value) -> list:
    if isinstance(value, dict):
        return [x for v in value.values() for x in _flatten(v)]
    if isinstance(value, list):
        return [x for v in value for x in _flatten(v)]
    return [value]


def test_no_personal_or_secret_value_survives_a_full_exchange() -> None:
    body = PERSONAL_AND_SECRET | SAFE | {"friends": [PERSONAL_AND_SECRET, PERSONAL_AND_SECRET]}
    exchange = sanitise_exchange(
        method="POST",
        url="https://api.example.com/v1/users/557711/contacts/alex.example@example.com?email=alex.example@example.com&api_key=live-key-998877&page=2",
        query_params=[("phone", "+994501234567")],
        request_headers=[("Authorization", f"Bearer {JWT}"), ("Cookie", "sid=abc"), ("X-Forwarded-For", "203.0.113.77"),
                         ("Content-Type", "application/json")],
        request_body=json.dumps(PERSONAL_AND_SECRET),
        status=200,
        response_headers=[("Set-Cookie", "sid=xyz"), ("Content-Type", "application/json"), ("X-User-Email", "alex.example@example.com")],
        response_body_kind="json", response_body_json=body, time_ms=120,
    )
    sent = exchange.model_dump_json()
    leaked = [v for v in [*_flatten(PERSONAL_AND_SECRET), "557711", "+994501234567", "sid=abc", "sid=xyz", "203.0.113.77"] if str(v) in sent]
    assert leaked == [], f"sent to AI: {leaked}"
    for kept in ["admin", "active", "2025-03-14T09:26:53Z", "USER_NOT_FOUND", '"count":3', '"score":9.5', '"verified":true', "application/json"]:
        assert kept in sent, kept
    assert exchange.url == "https://api.example.com/v1/users/{id}/contacts/{email}"
    assert exchange.status == 200 and exchange.time_ms == 120


@pytest.mark.parametrize(
    ("name", "kind"),
    [("email", "email"), ("contactEmail", "email"), ("phone_number", "phone"), ("mobile", "phone"), ("firstName", "name"),
     ("last_name", "name"), ("username", "name"), ("name", "name"), ("author", "name"), ("billing_address", "address"),
     ("zipCode", "address"), ("city", "location"), ("lat", "location"), ("date_of_birth", "date_of_birth"), ("dob", "date_of_birth"),
     ("passportNumber", "id_number"), ("ssn", "id_number"), ("iban", "payment"), ("cardNumber", "payment"), ("ip", "ip"),
     ("user_agent", "device"), ("avatar_url", "image"), ("id", "id"), ("user_id", "id"), ("orderId", "id"), ("uuid", "id"), ("age", "age")],
)
def test_personal_field_names(name: str, kind: str) -> None:
    assert personal_kind(name) == kind


@pytest.mark.parametrize("name", ["role", "status", "count", "title", "created_at", "price", "currency", "items", "valid", "width"])
def test_ordinary_field_names(name: str) -> None:
    assert personal_kind(name) is None


def test_placeholders_keep_the_type_so_tests_can_still_be_written() -> None:
    notes: set[str] = set()
    assert sanitize_value({"id": 7, "email": "a@b.co", "tags": None, "address": {"x": 1}, "verified_email": True}, notes) == {
        "id": "<id:integer>", "email": "<email:string>", "tags": None, "address": "<address:object>", "verified_email": "<email:boolean>",
    }
    assert "personal fields were replaced by placeholders" in notes


def test_secret_fields_are_removed_entirely() -> None:
    assert sanitize_value({"password": "p", "access_token": "t", "client_secret": {"a": 1}}, set()) == {
        "password": "<secret>", "access_token": "<secret>", "client_secret": "<secret>"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("admin", "admin"), ("in_progress", "in_progress"), ("NOT_FOUND", "NOT_FOUND"), ("v1.2", "v1.2"), ("", ""),
        ("2025-03-14", "2025-03-14"), ("2025-03-14T09:26:53.123+04:00", "2025-03-14T09:26:53.123+04:00"),
        ("someone@example.com", "<email>"), ("https://cdn.example.com/u/7.png", "<url>"),
        ("3f2b9c1e-1111-2222-3333-444455556666", "<uuid>"), ("192.168.1.10", "<ip>"), ("2001:db8::1", "<ip>"),
        ("+994 50 123 45 67", "<phone>"), ("(012) 555-0199", "<phone>"), ("4111111111111111", "<card>"),
        ("AZ21NABZ00000000137010001944", "<iban>"), (f"Bearer {JWT}", "<secret>"), (JWT, "<secret>"),
        ("Alex Example", "<string: 12 chars>"), ("Hello world, this is free text", "<string: 30 chars>"),
        ("Admin", "<string: 5 chars>"), ("12345", "<string: 5 chars>"), ("AZ1000", "AZ1000"),
    ],
)
def test_classify_string(value: str, expected: str) -> None:
    assert classify_string(value) == expected


def test_numbers_booleans_and_null_are_kept_but_long_digit_runs_are_not() -> None:
    values = [sanitize_value(v, set()) for v in [1, 2.5, 0, -3, True, None, 123456789, 4111111111111111]]
    assert values == [1, 2.5, 0, -3, True, None, "<number:integer>", "<number:integer>"]


def test_lists_keys_and_depth_are_limited() -> None:
    notes: set[str] = set()
    out = sanitize_value({"items": list(range(100)), "deep": {"a": {"b": {"c": {"d": {"e": {"f": 1}}}}}}, **{f"k{i}": i for i in range(40)}}, notes)
    assert out["items"] == [0, 1, 2, "<97 more items>"]
    assert "<more fields>" in out
    assert out["deep"]["a"]["b"]["c"]["d"] == {"e": "<object>"}
    assert any("lists were cut" in n for n in notes)


def test_object_keys_that_are_personal_values_are_replaced() -> None:
    out = sanitize_value({"someone@example.com": {"score": 1}, "+994501234567": 2}, set())
    assert set(out) == {"<email>", "<phone>"}


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://api.example.com/v1/users/42", "https://api.example.com/v1/users/{id}"),
        ("https://api.example.com/v1/users/42?token=abc&page=2#frag", "https://api.example.com/v1/users/{id}"),
        ("https://user:pw@api.example.com/x", "https://api.example.com/x"),
        ("http://127.0.0.1:8001/users/2", "http://<ip>:8001/users/{id}"),
        ("https://api.example.com/reset/aZ9-kQ2pL8mN4xR7vB1cT6yH", "https://api.example.com/reset/{token}"),
        ("https://api.example.com/people/Alex%20Example", "https://api.example.com/people/{value}"),
        ("https://api.example.com/files/report-2025.pdf", "https://api.example.com/files/report-2025.pdf"),
    ],
)
def test_sanitize_url(url: str, expected: str) -> None:
    assert sanitize_url(url) == expected


def test_headers_keep_names_and_only_safe_values() -> None:
    assert sanitize_headers([("Authorization", "Bearer x"), ("Content-Type", "application/json; charset=utf-8"),
                             ("X-User", "alex"), ("X-RateLimit-Remaining", "99"), ("Cookie", "a=1")]) == [
        ("authorization", "<secret>"), ("content-type", "application/json; charset=utf-8"), ("x-user", "<value>"),
        ("x-ratelimit-remaining", "99"), ("cookie", "<secret>")]


def test_free_text_is_cleaned_inline_and_shortened() -> None:
    text = f"Expected $.email == \"a@b.co\", got \"alex@example.com\" from 10.0.0.1, call +994 50 123 45 67, key {JWT}"
    cleaned = sanitize_text(text)
    assert "alex@example.com" not in cleaned and "10.0.0.1" not in cleaned and "123 45 67" not in cleaned and JWT not in cleaned
    assert cleaned.startswith("Expected $.email ==")
    assert len(sanitize_text("x" * 1000)) == 300


BODY = {"id": 1, "email": "a@example.com", "role": "admin", "items": [{"sku": "x"}, {"sku": "y"}]}


def test_sharing_off_sends_only_the_shape() -> None:
    exchange = sanitise_exchange(method="GET", url="https://api.example.com/u", status=200,
                                 response_body_kind="json", response_body_json=BODY, include_bodies=False)
    assert exchange.response_body == {"id": "integer", "email": "string", "role": "string", "items": [{"sku": "string"}, "<2 items>"]}
    assert exchange.body_included is False
    assert "admin" not in exchange.model_dump_json()
    assert any("shape only" in n for n in exchange.notes)


def test_sharing_can_only_reduce_what_is_sent() -> None:
    on = sanitise_exchange(method="GET", url="https://api.example.com/u", status=200, response_body_kind="json", response_body_json=BODY)
    off = sanitise_exchange(method="GET", url="https://api.example.com/u", status=200, response_body_kind="json", response_body_json=BODY, include_bodies=False)
    assert "a@example.com" not in on.model_dump_json() and "a@example.com" not in off.model_dump_json()
    assert "admin" in on.model_dump_json() and "admin" not in off.model_dump_json()


@pytest.mark.parametrize(("kind", "text", "expected"), [("text", "<html>Hi Alex</html>", "<text body: 20 chars>"), ("binary", None, "<binary body>"), ("empty", None, None)])
def test_non_json_bodies_are_described_not_sent(kind: str, text: str | None, expected: object) -> None:
    exchange = sanitise_exchange(method="GET", url="https://api.example.com/", status=200, response_body_kind=kind, response_body_text=text)
    assert exchange.response_body == expected


def test_request_text_body_is_described_not_sent() -> None:
    exchange = sanitise_exchange(method="POST", url="https://api.example.com/", request_body="name=Alex&card=4111111111111111", status=201)
    assert exchange.request_body == "<text body: 31 chars>"


def test_the_size_limit_falls_back_to_shape_then_to_nothing() -> None:
    big = {f"field{i}": [{"value": i, "label": "ok"}] * 3 for i in range(29)}
    shaped = sanitise_exchange(method="GET", url="https://api.example.com/", status=200, response_body_kind="json", response_body_json=big, max_chars=2500)
    assert any("shortened" in n for n in shaped.notes)
    assert isinstance(shaped.response_body, dict) and shaped.response_body["field0"] == [{"value": "integer", "label": "string"}, "<3 items>"]
    tiny = sanitise_exchange(method="GET", url="https://api.example.com/", status=200, response_body_kind="json", response_body_json=big, max_chars=1000)
    assert tiny.response_body == "<too large to send>"


def test_shape_of() -> None:
    assert shape_of({"a": [1, 2], "b": {"c": None}, "d": []}) == {"a": ["integer", "<2 items>"], "b": {"c": "null"}, "d": []}


def test_failure_input_is_sanitised_too() -> None:
    exchange = sanitise_exchange(method="GET", url="https://api.example.com/u/1", status=200)
    outcomes = [AssertionOutcome('$.email == "x@y.co"', False, '"alex@example.com"', 'Expected $.email == "x@y.co", got "alex@example.com".'),
                AssertionOutcome("status == 200", True, "status 200", "")]
    failure = sanitise_failure(exchange, "Alex's login test", outcomes)
    sent = failure.model_dump_json()
    assert "alex@example.com" not in sent and "x@y.co" not in sent
    assert len(failure.failed_rules) == 1
    assert failure.failed_rules[0].actual == '"<email>"'


def test_identical_input_gives_the_same_hash() -> None:
    a = sanitise_exchange(method="GET", url="https://api.example.com/u/1", status=200, response_body_kind="json", response_body_json=BODY)
    b = sanitise_exchange(method="GET", url="https://api.example.com/u/2", status=200, response_body_kind="json", response_body_json=BODY | {"email": "other@example.com"})
    assert input_hash(a, "test_generation") == input_hash(b, "test_generation")
    assert input_hash(a, "test_generation") != input_hash(a, "failure_analysis")
    assert len(input_hash(a, "x")) == 64
