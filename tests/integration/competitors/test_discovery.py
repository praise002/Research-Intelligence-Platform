import asyncio
import time

import httpx
import pytest

from src.competitors.pipes import rank_pages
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


def sitemap_site(paths: list[str], llms: list[str] | None = None):
    """A site whose sitemap lists `paths` in order."""
    entries = "".join(
        f"<url><loc>{p if '://' in p else f'https://grey.com{p}'}</loc></url>"
        for p in paths
    )
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{entries}</urlset>"
    )

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/sitemap.xml" and paths:
            return httpx.Response(200, text=sitemap)
        if request.url.path == "/llms.txt" and llms:
            return httpx.Response(
                200,
                text="\n".join(
                    p if "://" in p else f"https://grey.com{p}" for p in llms
                ),
            )
        return httpx.Response(404)

    return site


async def found(site, base_url: str = "https://grey.com") -> list[str]:
    pages = await make_discovery(site).discover(base_url)
    return [url.removeprefix("https://grey.com") for url, _ in pages]


async def test_discover_long_sitemap_keeps_useful_pages_listed_late():
    """AC-PIP-8."""
    filler = [f"/customers/story-{n}" for n in range(40)]
    late = ["/blog/launch", "/features/cards", "/product", "/pricing", "/"]

    paths = await found(sitemap_site(filler + late))

    assert paths[:5] == ["/", "/pricing", "/product", "/features/cards", "/blog/launch"]
    assert paths[5:] == filler[:5]


@pytest.mark.parametrize("code", ["nb", "nn", "ca", "fil", "zh-hant-tw"])
def test_rank_pages_puts_less_common_languages_after_english(code: str):
    urls = [f"https://grey.com/{code}/pricing", "https://grey.com/about"]

    assert rank_pages(urls, "https://grey.com", 10) == urls[::-1]


@pytest.mark.parametrize(
    "path",
    [
        "/careers",
        "/company/careers/engineer",
        "/jobs",
        "/contact",
        "/contact-us",
        "/login",
        "/sign-in",
        "/signup",
        "/register",
        "/legal/terms",
        "/privacy-policy",
        "/terms-of-service",
        "/cookie-policy",
        "/de/careers",
        "/Careers.html",
    ],
)
async def test_discover_leaves_out_pages_without_intelligence(path: str):
    assert await found(sitemap_site([path, "/about"])) == ["/about"]


async def test_discover_keeps_articles_that_only_mention_an_excluded_word():
    paths = ["/blog/privacy-first-payments", "/features/contactless"]

    assert sorted(await found(sitemap_site(paths))) == sorted(paths)


async def test_discover_prefers_english_pages_over_other_languages():
    translations = [f"/{code}/pricing" for code in ("de", "fr", "es", "ja", "pt-br")]

    paths = await found(sitemap_site([*translations, "/en/pricing", "/about"]))

    assert paths[:2] == ["/en/pricing", "/about"]
    assert paths[2:] == translations


async def test_discover_two_letter_product_page_is_not_taken_for_a_language():
    paths = await found(sitemap_site(["/de/pricing", "/ai"]))

    assert paths == ["/ai", "/de/pricing"]


async def test_discover_pricing_under_product_ranks_as_pricing():
    paths = await found(sitemap_site(["/product", "/blog/pricing", "/product/pricing"]))

    assert paths == ["/product/pricing", "/product", "/blog/pricing"]


def test_rank_pages_subdomain_root_is_not_the_home_page():
    urls = ["https://status.grey.com/", "https://grey.com/features"]

    ranked = rank_pages([*urls, "https://www.grey.com/"], "https://grey.com", 10)

    assert ranked == ["https://www.grey.com/", urls[1], urls[0]]


def test_rank_pages_leaves_out_a_careers_subdomain():
    urls = ["https://careers.grey.com/openings", "https://grey.com/about"]

    assert rank_pages(urls, "https://grey.com", 10) == [urls[1]]


async def test_discover_lists_each_page_once():
    paths = await found(sitemap_site(["/pricing", "/pricing/", "/pricing#plans"]))

    assert paths == ["/pricing"]


async def test_discover_ranks_llms_txt_pages_too():
    llms = [f"/notes/{n}" for n in range(15)] + ["/careers", "/pricing"]

    paths = await found(sitemap_site([], llms))

    assert paths[0] == "/pricing"
    assert len(paths) == 10 and "/careers" not in paths


async def test_discover_only_excluded_pages_uses_the_next_step():
    assert await found(sitemap_site(["/careers"], ["/docs"])) == ["/docs"]


async def test_discover_unsafe_page_is_replaced_by_the_next_best():
    others = [f"/notes/{n}" for n in range(12)]
    llms = ["http://internal.test/pricing", *others]

    assert await found(sitemap_site([], llms)) == others[:10]


async def test_discover_does_not_read_sitemaps_of_other_languages():
    """A real site listed every translation first and ran out the time limit."""

    def urlset(path: str) -> str:
        return (
            '<?xml version="1.0"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"<url><loc>https://grey.com{path}</loc></url></urlset>"
        )

    index = (
        '<?xml version="1.0"?>'
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<sitemap><loc>https://grey.com/es-es/sitemap.xml</loc></sitemap>"
        "<sitemap><loc>https://grey.com/zh-cn/blog/sitemap.xml</loc></sitemap>"
        "<sitemap><loc>https://grey.com/en-gb/sitemap.xml</loc></sitemap>"
        "<sitemap><loc>https://grey.com/main-sitemap.xml</loc></sitemap>"
        "</sitemapindex>"
    )
    bodies = {
        "/sitemap.xml": index,
        "/en-gb/sitemap.xml": urlset("/en-gb/features"),
        "/main-sitemap.xml": urlset("/pricing"),
    }

    def site(request: httpx.Request) -> httpx.Response:
        body = bodies.get(request.url.path)
        return httpx.Response(200, text=body) if body else httpx.Response(404)

    handler, requested = recording_paths(site)

    paths = await found(handler)

    assert paths == ["/pricing", "/en-gb/features"]
    assert not [p for p in requested if p.startswith(("/es-es", "/zh-cn"))]


def recording_paths(handler):
    paths: list[str] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return handler(request)

    return wrapped, paths


def test_rank_pages_counts_english_regional_copies_once():
    urls = [
        "https://grey.com/en-gb/pricing",
        "https://grey.com/en-gb/about",
        "https://grey.com/pricing",
        "https://grey.com/de/pricing",
    ]

    ranked = rank_pages(urls, "https://grey.com", 10)

    # The plain address wins; a copy with no plain version stays.
    assert ranked == [urls[2], urls[1], urls[3]]
