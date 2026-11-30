import json

import pytest

from app.services.redaction import (
    REDACTED,
    is_sensitive_name,
    redact_body,
    redact_json,
    redact_pairs,
    redact_text,
    redact_url,
    truncate,
)

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
GOOGLE_KEY = "AIza" + "B" * 35
AWS_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"
GITHUB = "ghp_" + "a" * 36
PRIVATE_KEY = "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIEow\n-----END RSA " + "PRIVATE KEY-----"


@pytest.mark.parametrize(
    "name",
    ["Authorization", "authorization", "Cookie", "Set-Cookie", "X-API-Key", "Proxy-Authorization", "X-Auth-Token",
     "access_token", "refresh-token", "client_secret", "Password", "user_password", "apiKey", "API_KEY", "private_key",
     "card_number", "creditCard", "cvv", "pin", "otp", "key", "code", "sig", "signature", "session", "state"],
)
def test_sensitive_names(name: str) -> None:
    assert is_sensitive_name(name)


@pytest.mark.parametrize("name", ["Accept", "Content-Type", "User-Agent", "page", "limit", "q", "id", "email", "name", "X-Request-Id"])
def test_ordinary_names_are_kept(name: str) -> None:
    assert not is_sensitive_name(name)


def test_short_param_names_are_kept_in_json_bodies() -> None:
    assert is_sensitive_name("code") and not is_sensitive_name("code", short_param_names=False)
    assert redact_json({"error": {"code": "not_found", "key": "users"}}) == {"error": {"code": "not_found", "key": "users"}}


def test_custom_api_key_header_names_are_redacted() -> None:
    assert redact_pairs([("X-Partner", "k-123"), ("X-Other", "fine")], ["x-partner"]) == [("X-Partner", REDACTED), ("X-Other", "fine")]


@pytest.mark.parametrize("secret", [f"Bearer {JWT}", JWT, GOOGLE_KEY, AWS_KEY, GITHUB, "sk-" + "x" * 30, "xoxb-1234567890-abc", PRIVATE_KEY, "Basic dXNlcjpwYXNzd29yZA=="])
def test_token_shaped_text_is_redacted_anywhere(secret: str) -> None:
    text = f"error: auth failed for {secret} (retry later)"
    cleaned = redact_text(text)
    assert secret not in cleaned
    assert REDACTED in cleaned
    assert cleaned.startswith("error: auth failed for")


def test_ordinary_text_is_untouched() -> None:
    text = "User 42 created at 2026-11-29T10:00:00Z, see https://api.example.com/users/42?page=2"
    assert redact_text(text) == text


def test_header_values_that_contain_tokens_are_redacted_even_under_odd_names() -> None:
    assert redact_pairs([("X-Debug", f"forwarded Bearer {JWT}")]) == [("X-Debug", f"forwarded {REDACTED}")]


def test_nested_json_is_redacted_without_changing_the_input() -> None:
    data = {"user": {"name": "Alex", "password": "hunter2", "profile": {"api_key": "k"}},
            "items": [{"token": "t1"}, {"title": f"uses {GOOGLE_KEY}"}], "count": 2, "ok": True, "none": None}
    original = json.dumps(data)
    cleaned = redact_json(data)
    assert cleaned == {"user": {"name": "Alex", "password": REDACTED, "profile": {"api_key": REDACTED}},
                       "items": [{"token": REDACTED}, {"title": f"uses {REDACTED}"}], "count": 2, "ok": True, "none": None}
    assert json.dumps(data) == original


def test_whole_objects_under_sensitive_keys_are_replaced() -> None:
    assert redact_json({"credentials": {"user": "a", "pass": "b"}}) == {"credentials": REDACTED}


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://api.example.com/users?page=2", "https://api.example.com/users?page=2"),
        ("https://api.example.com/x?access_token=abc&page=2", "https://api.example.com/x?access_token=[REDACTED]&page=2"),
        ("https://maps.example.com/geo?key=AIza123&q=baku", "https://maps.example.com/geo?key=[REDACTED]&q=baku"),
        ("https://user:pw@api.example.com/x", "https://api.example.com/x"),
        ("https://api.example.com/cb?code=oauth-code#token=frag", "https://api.example.com/cb?code=[REDACTED]"),
        ("https://api.example.com/x?q=a%20b&empty=", "https://api.example.com/x?q=a%20b&empty="),
    ],
)
def test_urls(url: str, expected: str) -> None:
    assert redact_url(url) == expected


def test_json_body_is_redacted_field_by_field() -> None:
    body = json.dumps({"email": "a@example.com", "password": "hunter2", "note": f"Bearer {JWT}"})
    stored = redact_body(body, 10_000)
    assert "hunter2" not in stored and JWT not in stored
    assert json.loads(stored) == {"email": "a@example.com", "password": REDACTED, "note": REDACTED}


def test_text_body_is_redacted_by_pattern() -> None:
    assert redact_body(f"token={GITHUB}&x=1", 10_000) == f"token={REDACTED}&x=1"


@pytest.mark.parametrize("body", [None, ""])
def test_empty_bodies_stay_empty(body: str | None) -> None:
    assert redact_body(body, 10) == body


def test_truncation_keeps_whole_characters_and_says_how_much_was_cut() -> None:
    assert truncate("abc", 3) == "abc"
    cut = truncate("ü" * 10, 7)
    assert cut.startswith("üüü\n…[truncated 14 bytes]")
    assert redact_body("x" * 5000, 100).endswith("…[truncated 4,900 bytes]")
