"""`src` is imported inside functions: this file can load before the test settings."""

import httpx
import pytest

PUBLIC_IP = "93.184.216.34"
DNS = {
    "grey.com": [PUBLIC_IP],
    "raenest.com": [PUBLIC_IP],
    "localhost": ["127.0.0.1"],
    "internal.test": ["10.0.0.5"],
}


def fake_resolver(host: str) -> list[str]:
    if host in DNS:
        return DNS[host]
    if host.replace(".", "").isdigit() or ":" in host:
        return [host]
    raise OSError(f"unknown host {host}")


def not_found(request: httpx.Request) -> httpx.Response:
    return httpx.Response(404)


def make_discovery(handler=not_found, **kwargs):
    from src.competitors.discovery import SiteDiscovery

    transport = httpx.MockTransport(handler)
    return SiteDiscovery(
        resolver=fake_resolver, transport=transport, async_transport=transport, **kwargs
    )


@pytest.fixture(autouse=True)
def offline_discovery(app):
    """No competitor test reaches the internet; every site answers 404."""
    from src.competitors.dependencies import get_site_discovery

    app.dependency_overrides[get_site_discovery] = lambda: make_discovery()
