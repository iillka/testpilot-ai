import ipaddress

import pytest

from app.services.url_guard import DnsResolutionError, UrlBlockedError, check_url, is_public_ip
from tests.conftest import make_settings
from tests.fakes import PUBLIC_V4, PUBLIC_V4_B, PUBLIC_V6, fake_resolver, run

TEST = make_settings(app_env="test")
DEV = make_settings(app_env="development", mock_api_url="http://127.0.0.1:8001")
DNS = fake_resolver({
    "api.example.com": [PUBLIC_V4],
    "dual.example.com": [PUBLIC_V6, PUBLIC_V4],
    "internal.example.com": ["10.0.0.7"],
    "mixed.example.com": [PUBLIC_V4, "192.168.1.1"],
    "rebind.example.com": ["127.0.0.1"],
    "metadata.example.com": ["169.254.169.254"],
    "localhost": ["127.0.0.1", "::1"],
    "scoped.example.com": ["fe80::1%en0"],
    "garbage.example.com": ["not-an-ip"],
    "xn--bcher-kva.example": [PUBLIC_V4_B],
})


def check(url: str, settings=TEST):
    return run(check_url(url, settings, DNS))


def test_public_host_is_allowed_and_pinned_to_the_checked_ip() -> None:
    target = check("https://api.example.com/v1/users?x=1")
    assert str(target.ip) == PUBLIC_V4
    assert target.host == "api.example.com"
    assert target.port == 443
    assert target.host_header == "api.example.com"
    assert str(target.pinned_url) == f"https://{PUBLIC_V4}/v1/users?x=1"
    assert target.allowlisted is False


def test_non_default_port_goes_into_the_host_header() -> None:
    target = check("http://api.example.com:8080/x")
    assert target.host_header == "api.example.com:8080"
    assert str(target.pinned_url) == f"http://{PUBLIC_V4}:8080/x"


def test_ipv4_is_preferred_when_both_families_resolve() -> None:
    assert str(check("https://dual.example.com/").ip) == PUBLIC_V4


def test_public_ip_literals_are_allowed_without_dns() -> None:
    assert str(check(f"http://{PUBLIC_V4}/").ip) == PUBLIC_V4
    v6 = check(f"http://[{PUBLIC_V6}]:8080/")
    assert v6.host_header == f"[{PUBLIC_V6}]:8080"
    assert str(v6.pinned_url).startswith(f"http://[{PUBLIC_V6}]:8080")


def test_international_names_use_the_ascii_form() -> None:
    target = check("https://bücher.example/")
    assert target.host == "xn--bcher-kva.example"
    assert target.host_header == "xn--bcher-kva.example"


def test_the_mock_api_is_allowed_only_in_development() -> None:
    target = check("http://127.0.0.1:8001/ok", DEV)
    assert target.allowlisted is True
    with pytest.raises(UrlBlockedError):
        check("http://127.0.0.1:8001/ok", TEST)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://api.example.com/file",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "gopher://api.example.com/",
        "http:///no-host",
        "not a url at all",
        "",
    ],
)
def test_only_http_and_https_urls_with_a_host(url: str) -> None:
    with pytest.raises(UrlBlockedError):
        check(url)


def test_credentials_in_the_url_are_refused() -> None:
    with pytest.raises(UrlBlockedError, match="Authorization tab"):
        check("https://user:secret@api.example.com/")


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/", "http://127.1.2.3:8000/", "http://0.0.0.0/", "http://10.1.2.3/",
        "http://172.16.0.1/", "http://192.168.0.10/", "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/", "http://224.0.0.1/", "http://255.255.255.255/", "http://192.0.2.1/",
        "http://[::1]/", "http://[::]/", "http://[fe80::1]/", "http://[fc00::1]/", "http://[ff02::1]/",
        "http://[::ffff:127.0.0.1]/", "http://[::ffff:10.0.0.1]/", "http://[2002:7f00:1::]/",
        "http://127.0.0.1:8000/api/v1/health",
    ],
)
def test_private_loopback_link_local_and_reserved_ip_literals_are_blocked(url: str) -> None:
    with pytest.raises(UrlBlockedError, match="private or local network"):
        check(url)


@pytest.mark.parametrize(
    "host",
    ["internal.example.com", "mixed.example.com", "rebind.example.com", "metadata.example.com", "localhost", "scoped.example.com"],
)
def test_names_that_resolve_to_non_public_addresses_are_blocked(host: str) -> None:
    with pytest.raises(UrlBlockedError):
        check(f"http://{host}/")


def test_unknown_host_is_a_dns_error_not_a_block() -> None:
    with pytest.raises(DnsResolutionError, match="nope.example.com"):
        check("https://nope.example.com/")


def test_dns_answers_that_are_not_ip_addresses_are_ignored() -> None:
    with pytest.raises(DnsResolutionError):
        check("https://garbage.example.com/")


def test_slow_dns_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    import app.services.url_guard as guard

    monkeypatch.setattr(guard, "DNS_TIMEOUT_SECONDS", 0.05)

    async def never(host: str, port: int) -> list[str]:
        await asyncio.sleep(5)
        return [PUBLIC_V4]

    with pytest.raises(DnsResolutionError):
        run(check_url("https://slow.example.com/", TEST, never))


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("8.8.8.8", True), (PUBLIC_V4, True), (PUBLIC_V6, True),
        ("10.0.0.1", False), ("127.0.0.1", False), ("169.254.1.1", False), ("100.64.1.1", False),
        ("::ffff:8.8.8.8", True), ("::ffff:192.168.1.1", False), ("2001:db8::1", False),
        ("2001::1", False),
    ],
)
def test_is_public_ip(address: str, public: bool) -> None:
    assert is_public_ip(ipaddress.ip_address(address)) is public
