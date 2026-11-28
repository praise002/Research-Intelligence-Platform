import asyncio
import time

import httpx

from tests.integration.competitors.conftest import make_discovery

PRIVATE_TARGET = "http://169.254.169.254/latest/meta-data"


def recording(handler):
    hosts: list[str] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        hosts.append(request.headers["host"])
        return handler(request)

    return wrapped, hosts


async def test_discover_redirect_to_private_address_is_not_followed():
    handler, hosts = recording(
        lambda request: httpx.Response(302, headers={"location": PRIVATE_TARGET})
    )

    pages = await make_discovery(handler).discover("https://grey.com")

    assert set(hosts) == {"grey.com"}
    assert pages[0] == ("https://grey.com/pricing", "website")


async def test_discover_private_sitemap_entries_are_not_fetched_or_returned():
    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=f"Sitemap: {PRIVATE_TARGET}.xml\n")
        if request.url.path == "/llms.txt":
            return httpx.Response(
                200, text="http://internal.test/admin\nhttps://grey.com/docs\n"
            )
        return httpx.Response(404)

    handler, hosts = recording(site)

    pages = await make_discovery(handler).discover("https://grey.com")

    assert set(hosts) == {"grey.com"}
    assert pages == [("https://grey.com/docs", "website")]


async def test_discover_reads_pages_from_sitemap():
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://grey.com/pricing</loc></url></urlset>"
    )

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/sitemap.xml":
            return httpx.Response(200, text=sitemap)
        return httpx.Response(404)

    pages = await make_discovery(site).discover("https://grey.com")

    assert pages == [("https://grey.com/pricing", "website")]


async def test_discover_slow_site_returns_fallback_within_time_limit():
    def slow(request: httpx.Request) -> httpx.Response:
        time.sleep(0.3)
        return httpx.Response(404)

    started = time.monotonic()
    pages = await make_discovery(slow, timeout_seconds=0.5).discover("https://grey.com")

    assert time.monotonic() - started < 1.5
    assert [url for url, _ in pages][0] == "https://grey.com/pricing"


async def test_discover_time_limit_covers_every_step():
    """The limit is overall: a slow llms.txt must not add its own wait on top."""

    async def slow_llms(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200, text="https://grey.com/late\n")

    discovery = make_discovery(timeout_seconds=0.5)
    discovery.async_transport = httpx.MockTransport(slow_llms)

    started = time.monotonic()
    pages = await discovery.discover("https://grey.com")

    assert time.monotonic() - started < 1.5
    assert pages[0][0] == "https://grey.com/pricing"


async def test_discover_slow_site_keeps_pages_already_found():
    """Running out of time must not throw away what the sitemap walk found."""
    sitemap = (
        '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://grey.com/real-page</loc></url></urlset>"
    )

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="Sitemap: https://grey.com/map.xml\n")
        if request.url.path == "/map.xml":
            return httpx.Response(200, text=sitemap)
        time.sleep(0.2)
        return httpx.Response(404)

    pages = await make_discovery(site, timeout_seconds=1).discover("https://grey.com")

    assert pages == [("https://grey.com/real-page", "website")]
