"""R-PIP-3 and R-PIP-5: pages are fetched safely, politely and with a backup."""

import asyncio

import httpx
import pytest

from src.config import settings
from src.providers.page_extractor import WebPageExtractor

PUBLIC = "93.184.216.34"
SITE = "https://acme.example"
ARTICLE = (
    "<html><body><article><h1>Pricing</h1>"
    "<p>The Team plan costs $49 per month and includes unlimited projects for "
    "every member of the workspace.</p>"
    "<p>The Business plan adds single sign-on, audit logs and priority support "
    "for larger companies that need them.</p>"
    "</article></body></html>"
)


class FakeFirecrawl:
    def __init__(self, text: str | None = "Backup text") -> None:
        self.text = text
        self.urls: list[str] = []

    async def scrape(self, url: str) -> str | None:
        self.urls.append(url)
        return self.text


class Site:
    """A fake website: path -> response, or an exception to raise."""

    def __init__(self, pages: dict, robots=None) -> None:
        self.pages = {"/robots.txt": robots or httpx.Response(404), **pages}
        self.requests: list[httpx.Request] = []

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.pages.get(request.url.path, httpx.Response(404))
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            return await reply()
        return reply

    @property
    def paths(self) -> list[str]:
        return [request.url.path for request in self.requests]


def html(body: str = ARTICLE, status: int = 200) -> httpx.Response:
    return httpx.Response(
        status, text=body, headers={"content-type": "text/html; charset=utf-8"}
    )


def redirect(location: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": location})


def robots(rules: str) -> httpx.Response:
    return httpx.Response(200, text=rules)


def extractor(site: Site, firecrawl=None, addresses=None) -> WebPageExtractor:
    addresses = addresses or {}
    return WebPageExtractor(
        firecrawl=firecrawl or FakeFirecrawl(),
        resolver=lambda host: [addresses.get(host, PUBLIC)],
        transport=httpx.MockTransport(site.handle),
    )


async def test_extract_readable_page_returns_its_text_without_backup():
    site, backup = Site({"/pricing": html()}), FakeFirecrawl()

    text = await extractor(site, backup).extract(f"{SITE}/pricing")

    assert "$49 per month" in text
    assert "<p>" not in text
    assert backup.urls == []
    assert {r.headers["user-agent"] for r in site.requests} == {
        settings.CRAWLER_USER_AGENT
    }


@pytest.mark.parametrize(
    ("rules", "path"),
    [
        ("User-agent: *\nDisallow: /pricing", "/pricing"),
        ("User-agent: *\nDisallow: /*/private$", "/team/private"),
        ("User-agent: ResearchBot\nDisallow: /", "/pricing"),
    ],
)
async def test_extract_disallowed_by_robots_is_never_fetched(rules, path):
    site, backup = Site({path: html()}, robots(rules)), FakeFirecrawl()

    assert await extractor(site, backup).extract(f"{SITE}{path}") is None
    assert site.paths == ["/robots.txt"]
    assert backup.urls == []


@pytest.mark.parametrize(
    ("reply", "allowed"),
    [
        (httpx.Response(404), True),
        (httpx.Response(403), False),
        (httpx.Response(429), False),
        (httpx.Response(500), False),
        (httpx.ConnectError("down"), False),
    ],
)
async def test_extract_unavailable_robots_decides_access(reply, allowed):
    site, backup = Site({"/pricing": html()}, reply), FakeFirecrawl()

    text = await extractor(site, backup).extract(f"{SITE}/pricing")

    assert (text is not None) is allowed
    assert backup.urls == []


async def test_extract_reads_robots_once_per_site():
    site = Site({"/a": html(), "/b": html()})
    pages = extractor(site)

    await asyncio.gather(pages.extract(f"{SITE}/a"), pages.extract(f"{SITE}/b"))

    assert site.paths.count("/robots.txt") == 1


async def test_extract_follows_allowed_redirect():
    site = Site({"/old": redirect("/pricing"), "/pricing": html()})

    assert "$49" in await extractor(site).extract(f"{SITE}/old")


async def test_extract_redirect_to_disallowed_page_is_not_followed():
    site = Site(
        {"/old": redirect("/private"), "/private": html()},
        robots("User-agent: *\nDisallow: /private"),
    )
    backup = FakeFirecrawl()

    assert await extractor(site, backup).extract(f"{SITE}/old") is None
    assert "/private" not in site.paths
    assert backup.urls == []


async def test_extract_private_address_makes_no_request():
    site, backup = Site({"/": html()}), FakeFirecrawl()
    pages = extractor(site, backup, {"internal.example": "10.0.0.5"})

    assert await pages.extract("http://internal.example/") is None
    assert site.requests == []
    assert backup.urls == []


async def test_extract_redirect_to_private_address_is_refused():
    site = Site({"/old": redirect("http://internal.example/secret")})
    backup = FakeFirecrawl()
    pages = extractor(site, backup, {"internal.example": "169.254.169.254"})

    assert await pages.extract(f"{SITE}/old") is None
    assert "/secret" not in site.paths
    assert backup.urls == []


@pytest.mark.parametrize(
    "reply",
    [
        html(status=403),
        html(status=503),
        httpx.ConnectError("refused"),
        html("<html><body><div id='app'></div></body></html>"),
    ],
    ids=["blocked", "server-error", "unreachable", "needs-javascript"],
)
async def test_extract_unreadable_page_uses_backup(reply):
    site, backup = Site({"/pricing": reply}), FakeFirecrawl()

    text = await extractor(site, backup).extract(f"{SITE}/pricing")

    assert text == "Backup text"
    assert backup.urls == [f"{SITE}/pricing"]


async def test_extract_slow_page_times_out_and_uses_backup(monkeypatch):
    monkeypatch.setattr(settings, "PAGE_TIMEOUT_SECONDS", 0.05)

    async def stall():
        await asyncio.sleep(5)

    backup = FakeFirecrawl()

    text = await extractor(Site({"/slow": stall}), backup).extract(f"{SITE}/slow")

    assert text == "Backup text"


@pytest.mark.parametrize(
    "reply",
    [
        html(status=401),
        html(status=404),
        html(status=410),
        httpx.Response(
            200, content=b"%PDF", headers={"content-type": "application/pdf"}
        ),
    ],
    ids=["login", "missing", "gone", "pdf"],
)
async def test_extract_page_not_worth_a_credit_skips_backup(reply):
    site, backup = Site({"/x": reply}), FakeFirecrawl()

    assert await extractor(site, backup).extract(f"{SITE}/x") is None
    assert backup.urls == []


async def test_extract_oversized_page_is_dropped(monkeypatch):
    monkeypatch.setattr(settings, "MAX_PAGE_BYTES", 100)
    backup = FakeFirecrawl()

    pages = extractor(Site({"/big": html()}), backup)

    assert await pages.extract(f"{SITE}/big") is None
    assert backup.urls == []


async def test_extract_failing_backup_returns_none():
    pages = extractor(Site({"/x": html(status=503)}), FakeFirecrawl(None))

    assert await pages.extract(f"{SITE}/x") is None
