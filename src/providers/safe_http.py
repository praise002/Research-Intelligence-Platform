"""
HTTP access for URLs that users or remote sites control (server-side request
forgery protection).

Only public addresses are allowed. The transports resolve a host, check every
address, then connect to the checked address, so a DNS answer cannot change
between the check and the connection. Redirects pass through the same check.

Clients using these transports must set `trust_env=False`, or a proxy from the
environment would bypass them.
"""

import asyncio
import ipaddress
import socket
from collections.abc import Callable

import httpx

Resolver = Callable[[str], list[str]]

ALLOWED_SCHEMES = {"http", "https"}
# IPv6 ranges that carry an IPv4 address inside them, so a public-looking
# address can end at a private one. `ipaddress` calls some of them global.
BLOCKED_NETWORKS = [
    ipaddress.ip_network(network)
    for network in (
        "::/96",  # IPv4-compatible
        "64:ff9b::/96",  # NAT64
        "64:ff9b:1::/48",  # local-use NAT64
        "2001::/32",  # Teredo
        "2002::/16",  # 6to4
    )
]


class UnsafeUrlError(Exception):
    """The URL points somewhere the server must not connect to."""


def resolve_host(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, None)]


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if any(ip in network for network in BLOCKED_NETWORKS):
        return False
    return ip.is_global and not ip.is_multicast


def check_url(url: str, resolver: Resolver = resolve_host) -> str:
    """Return a checked address for the URL's host, or raise UnsafeUrlError."""
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise UnsafeUrlError("The URL is not valid") from exc
    if parsed.scheme not in ALLOWED_SCHEMES or not parsed.host:
        raise UnsafeUrlError("Only http and https URLs with a host are allowed")
    try:
        addresses = resolver(parsed.host)
    except (OSError, UnicodeError) as exc:
        raise UnsafeUrlError(f"The host {parsed.host} could not be resolved") from exc
    if not addresses or not all(_is_public(address) for address in addresses):
        raise UnsafeUrlError(f"The host {parsed.host} is not a public address")
    # IPv4 first: only one address is tried, and IPv6 egress is often missing.
    return next((a for a in addresses if ":" not in a), addresses[0])


def _pin(request: httpx.Request, address: str) -> httpx.Request:
    """Send to `address` while keeping the Host header and TLS name."""
    return httpx.Request(
        method=request.method,
        url=request.url.copy_with(host=address),
        headers=request.headers,
        stream=request.stream,
        extensions={**request.extensions, "sni_hostname": request.url.host},
    )


class SafeTransport(httpx.BaseTransport):
    def __init__(self, resolver: Resolver, inner: httpx.BaseTransport) -> None:
        self.resolver = resolver
        self.inner = inner

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        address = check_url(str(request.url), self.resolver)
        return self.inner.handle_request(_pin(request, address))

    def close(self) -> None:
        self.inner.close()


class SafeAsyncTransport(httpx.AsyncBaseTransport):
    def __init__(self, resolver: Resolver, inner: httpx.AsyncBaseTransport) -> None:
        self.resolver = resolver
        self.inner = inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        address = await asyncio.to_thread(check_url, str(request.url), self.resolver)
        return await self.inner.handle_async_request(_pin(request, address))

    async def aclose(self) -> None:
        await self.inner.aclose()
