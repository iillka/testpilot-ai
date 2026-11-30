import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from app.config import Settings
from app.services.allowlist import is_dev_allowlisted

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], Awaitable[list[str]]]

DEFAULT_PORTS = {"http": 80, "https": 443}
DNS_TIMEOUT_SECONDS = 5.0


class UrlBlockedError(Exception):
    pass


class DnsResolutionError(Exception):
    pass


@dataclass(frozen=True)
class Target:
    url: httpx.URL
    host: str
    port: int
    ip: IPAddress
    allowlisted: bool

    @property
    def host_is_ip(self) -> bool:
        try:
            ipaddress.ip_address(self.host)
            return True
        except ValueError:
            return False

    @property
    def host_header(self) -> str:
        name = f"[{self.host}]" if ":" in self.host else self.host
        default = DEFAULT_PORTS[self.url.scheme]
        return name if self.port == default else f"{name}:{self.port}"

    @property
    def pinned_url(self) -> httpx.URL:
        return self.url.copy_with(host=str(self.ip))


async def system_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def is_public_ip(ip: IPAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_ip(ip.ipv4_mapped)
        if ip.sixtofour is not None or ip.teredo is not None:
            return False
    return ip.is_global and not ip.is_multicast


def _parse(url: str) -> httpx.URL:
    try:
        parsed = httpx.URL(url.strip())
    except (httpx.InvalidURL, ValueError, TypeError):
        raise UrlBlockedError("This is not a valid URL.") from None
    if parsed.scheme not in DEFAULT_PORTS:
        raise UrlBlockedError("Only http:// and https:// URLs can be requested.")
    if not parsed.host:
        raise UrlBlockedError("The URL has no host name.")
    if parsed.userinfo:
        raise UrlBlockedError("Don't put a username or password in the URL. Use the Authorization tab instead.")
    return parsed


async def check_url(url: str, settings: Settings, resolver: Resolver = system_resolver) -> Target:
    parsed = _parse(url)
    host = parsed.raw_host.decode("ascii").lower()
    port = parsed.port or DEFAULT_PORTS[parsed.scheme]
    allowlisted = is_dev_allowlisted(str(parsed), settings)

    try:
        ips: list[IPAddress] = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            raw = await asyncio.wait_for(resolver(host, port), timeout=DNS_TIMEOUT_SECONDS)
        except (OSError, TimeoutError, UnicodeError) as exc:
            raise DnsResolutionError(f"Could not find the host {host}.") from exc
        ips = []
        for address in raw:
            try:
                ip = ipaddress.ip_address(address.split("%", 1)[0])
            except ValueError:
                continue
            if ip not in ips:
                ips.append(ip)
        if not ips:
            raise DnsResolutionError(f"Could not find the host {host}.")
        ips.sort(key=lambda ip: ip.version)

    if not allowlisted and not all(is_public_ip(ip) for ip in ips):
        raise UrlBlockedError(
            "This address is on a private or local network. TestPilot only calls public addresses, "
            "to protect your computer and network."
        )
    return Target(url=parsed, host=host, port=port, ip=ips[0], allowlisted=allowlisted)
