import asyncio
import time

import httpx
import pytest

from src.competitors.exceptions import SourceDiscoveryFailed
from src.competitors.pipes import rank_pages
from tests.integration.competitors.conftest import live_site, make_discovery

PRIVATE_TARGET = "http://169.254.169.254/latest/meta-data"


def recording(handler):
    hosts: list[str] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        hosts.append(request.headers["host"])
        return handler(request)

    return wrapped, hosts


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
        if "sitemap" in request.url.path:
            time.sleep(0.3)
        return live_site(request)

    started = time.monotonic()
    pages = await make_discovery(slow, timeout_seconds=0.5).discover("https://grey.com")

    assert time.monotonic() - started < 1.5
    assert [url for url, _ in pages][0] == "https://grey.com"


async def test_discover_time_limit_covers_every_step():
    """The limit is overall: a slow llms.txt must not add its own wait on top."""

    async def slow_llms(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200, text="https://grey.com/late\n")

    discovery = make_discovery(live_site, timeout_seconds=0.5)
    discovery.async_transport = httpx.MockTransport(slow_llms)

    started = time.monotonic()
    with pytest.raises(SourceDiscoveryFailed):
        await discovery.discover("https://grey.com")

    assert time.monotonic() - started < 1.5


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


# 013.1: pages that do not exist are never saved, and robots.txt is obeyed (R-DIS-1, 2, 12)


def answering(paths: dict[str, int], robots: str | None = None):
    """A site with no sitemap or llms.txt whose pages answer with these statuses."""
    requested: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        requested.append(path)
        if path == "/robots.txt":
            return httpx.Response(200, text=robots) if robots else httpx.Response(404)
        return httpx.Response(paths.get(path, 404))

    return site, requested


async def test_discover_no_sitemap_saves_only_pages_that_answer():
    site, _ = answering({"/": 200, "/pricing": 200, "/about": 200})

    pages = await make_discovery(site).discover("https://grey.com")

    assert pages == [
        ("https://grey.com", "website"),
        ("https://grey.com/pricing", "website"),
        ("https://grey.com/about", "website"),
    ]


async def test_discover_no_sitemap_and_only_the_home_page_answers_saves_it():
    site, _ = answering({"/": 200})

    pages = await make_discovery(site).discover("https://grey.com")

    assert pages == [("https://grey.com", "website")]


async def test_discover_home_page_that_refuses_robots_is_still_reached():
    """A 403 means the site is up: the page is kept, the guessed paths that answer too."""
    site, _ = answering({"/": 403, "/pricing": 200})

    pages = await make_discovery(site).discover("https://grey.com")

    assert [url for url, _ in pages] == ["https://grey.com", "https://grey.com/pricing"]


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_discover_home_page_failing_temporarily_raises(status: int):
    from src.competitors.exceptions import SourceDiscoveryFailed

    site, _ = answering({"/": status, "/pricing": 200})

    with pytest.raises(SourceDiscoveryFailed):
        await make_discovery(site).discover("https://grey.com")


async def test_discover_site_that_does_not_answer_raises():
    from src.competitors.exceptions import SourceDiscoveryFailed

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(SourceDiscoveryFailed):
        await make_discovery(down).discover("https://grey.com")


async def test_discover_site_where_nothing_exists_raises():
    from src.competitors.exceptions import SourceDiscoveryFailed

    site, _ = answering({})

    with pytest.raises(SourceDiscoveryFailed):
        await make_discovery(site).discover("https://grey.com")


async def test_discover_redirect_to_private_address_raises_without_following_it():
    from src.competitors.exceptions import SourceDiscoveryFailed

    handler, hosts = recording(
        lambda request: httpx.Response(302, headers={"location": PRIVATE_TARGET})
    )

    with pytest.raises(SourceDiscoveryFailed):
        await make_discovery(handler).discover("https://grey.com")

    assert set(hosts) == {"grey.com"}


async def test_discover_leaves_out_sitemap_pages_that_robots_txt_forbids():
    robots = "User-agent: *\nDisallow: /pricing\n"
    paths = ["/pricing", "/features", "/blog"]
    site = sitemap_site(paths)
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        return site(request)

    pages = await make_discovery(handler).discover("https://grey.com")

    assert [url for url, _ in pages] == [
        "https://grey.com/features",
        "https://grey.com/blog",
    ]
    assert "/pricing" not in requested


async def test_discover_robots_rule_for_this_crawler_applies():
    from src.config import settings

    robots = f"User-agent: {settings.CRAWLER_USER_AGENT}\nDisallow: /features\n"
    site, requested = answering(
        {"/": 200, "/pricing": 200, "/features": 200}, robots=robots
    )

    pages = await make_discovery(site).discover("https://grey.com")

    assert [url for url, _ in pages] == ["https://grey.com", "https://grey.com/pricing"]
    assert "/features" not in requested


async def test_discover_site_forbidding_everything_raises_and_requests_no_page():
    from src.competitors.exceptions import SiteForbidsDiscovery

    site, requested = answering(
        {"/": 200, "/pricing": 200}, robots="User-agent: *\nDisallow: /\n"
    )

    with pytest.raises(SiteForbidsDiscovery):
        await make_discovery(site).discover("https://grey.com")

    assert not {"/", "/pricing", "/features", "/blog", "/about"} & set(requested)


async def test_discover_robots_txt_refusing_the_request_raises():
    from src.competitors.exceptions import SiteForbidsDiscovery

    def site(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403 if request.url.path == "/robots.txt" else 200)

    with pytest.raises(SiteForbidsDiscovery):
        await make_discovery(site).discover("https://grey.com")


async def test_discover_when_every_listed_page_is_forbidden_the_site_is_forbidden():
    from src.competitors.exceptions import SiteForbidsDiscovery

    sitemap = sitemap_site(["/pricing"])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return sitemap(request)

    with pytest.raises(SiteForbidsDiscovery):
        await make_discovery(handler).discover("https://grey.com")


# 013.4: llms.txt links in Markdown form, and a size limit (R-DIS-13)


def llms_site(text: str):
    """A site whose only listing is this llms.txt."""

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/llms.txt":
            return httpx.Response(200, text=text)
        return httpx.Response(404)

    return site


async def test_discover_reads_markdown_links_in_llms_txt():
    text = (
        "# Grey\n\n> Payments for everyone\n\n## Docs\n\n"
        "- [Pricing](https://grey.com/pricing): our plans\n"
        "- [Changelog](https://grey.com/changelog)\n"
    )

    assert await found(llms_site(text)) == ["/pricing", "/changelog"]


async def test_discover_resolves_relative_links_in_llms_txt():
    text = "- [Pricing](/pricing)\n- [Docs](docs/start)\n- [Blog](./blog)\n"

    assert await found(llms_site(text)) == ["/pricing", "/blog", "/docs/start"]


async def test_discover_reads_markdown_links_with_titles_and_angle_brackets():
    text = (
        '- [Pricing](https://grey.com/pricing "Our plans")\n'
        "- [Features](<https://grey.com/features>)\n"
        "- [Blog](  https://grey.com/blog  )\n"
    )

    assert await found(llms_site(text)) == ["/pricing", "/features", "/blog"]


async def test_discover_reads_several_links_on_one_line_and_bare_addresses():
    text = (
        "[Pricing](https://grey.com/pricing) and [Blog](https://grey.com/blog)\n"
        "https://grey.com/changelog\n"
    )

    assert await found(llms_site(text)) == ["/pricing", "/blog", "/changelog"]


@pytest.mark.parametrize(
    "href",
    [
        "mailto:hi@grey.com",
        "#pricing",
        "javascript:alert(1)",
        "ftp://grey.com/file",
        "tel:+123",
        "",
    ],
)
async def test_discover_ignores_llms_txt_links_that_are_not_pages(href: str):
    text = f"- [Bad]({href})\n- [Docs](https://grey.com/docs)\n"

    assert await found(llms_site(text)) == ["/docs"]


async def test_discover_reads_only_the_first_500000_bytes_of_llms_txt():
    filler = "<!-- " + "x" * 90 + " -->\n"
    head = "- [Pricing](https://grey.com/pricing)\n"
    body = filler * (500_000 // len(filler) + 10)
    text = head + body + "- [Late](https://grey.com/late)\n"
    assert len(text.encode()) > 500_000

    assert await found(llms_site(text)) == ["/pricing"]


async def test_discover_drops_the_link_cut_by_the_llms_txt_size_limit():
    from src.competitors.discovery import MAX_LLMS_BYTES

    head = "https://grey.com/pricing\n"
    cut = "https://grey.com/blog-archive-entry"
    padding = "#" * (MAX_LLMS_BYTES - len(head) - 1 - 17) + "\n"
    text = head + padding + cut + "\n"
    # The limit falls inside the last address.
    assert len((head + padding).encode()) + 17 == MAX_LLMS_BYTES

    assert await found(llms_site(text)) == ["/pricing"]


async def test_discover_stops_downloading_a_huge_llms_txt():
    served = 0

    def huge(request: httpx.Request) -> httpx.Response:
        nonlocal served
        if request.url.path != "/llms.txt":
            return httpx.Response(404)

        async def chunks():
            nonlocal served
            yield b"https://grey.com/pricing\n"
            for _ in range(200):  # 20 MB offered
                served += 1
                yield b"#" * 100_000

        return httpx.Response(200, content=chunks())

    await found(huge)

    assert served < 20


# 013.5: the well-known pages are always checked, beside what the listings give (R-DIS-14)


def listed_and_answering(listed: list[str], answering: dict[str, int], robots=None):
    """A site whose sitemap lists `listed`; other pages answer as given."""
    sitemap = sitemap_site(listed)
    requested: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        requested.append(path)
        if path == "/robots.txt" and robots:
            return httpx.Response(200, text=robots)
        if path in answering:
            return httpx.Response(answering[path])
        return sitemap(request)

    return site, requested


FILLER = [f"/customers/story-{n}" for n in range(40)]


async def test_discover_adds_a_pricing_page_the_sitemap_did_not_list():
    """AC-DIS-12: a large site's sitemap was read in part, or lacks the page."""
    site, _ = listed_and_answering(FILLER, {"/pricing": 200})

    paths = await found(site)

    assert paths[0] == "/pricing"
    assert len(paths) == 10


async def test_discover_adds_the_home_page_and_guessed_paths_that_answer():
    site, _ = listed_and_answering(
        FILLER, {"/": 200, "/pricing": 200, "/features": 200, "/blog": 200}
    )

    paths = await found(site)

    assert paths[:4] == ["", "/pricing", "/features", "/blog"]  # "" is the home page


async def test_discover_lists_the_home_page_once_when_the_sitemap_has_it_too():
    site, _ = listed_and_answering(["/", "/docs"], {"/": 200})

    paths = await found(site)

    assert len([p for p in paths if p in ("", "/")]) == 1


async def test_discover_leaves_out_well_known_pages_that_do_not_exist():
    site, _ = listed_and_answering(FILLER, {"/pricing": 200, "/about": 404})

    paths = await found(site)

    assert "/about" not in paths
    assert "/features" not in paths


async def test_discover_lists_a_well_known_page_once_when_the_sitemap_has_it_too():
    site, _ = listed_and_answering(["/pricing", "/docs"], {"/pricing": 200})

    paths = await found(site)

    assert paths.count("/pricing") == 1
    assert "/docs" in paths


async def test_discover_does_not_add_a_well_known_page_robots_txt_forbids():
    site, requested = listed_and_answering(
        FILLER, {"/pricing": 200}, robots="User-agent: *\nDisallow: /pricing\n"
    )

    paths = await found(site)

    assert "/pricing" not in paths
    assert "/pricing" not in requested


@pytest.mark.parametrize("status", [429, 503])
async def test_discover_keeps_the_listed_pages_when_the_home_page_fails(status: int):
    site, _ = listed_and_answering(["/docs", "/changelog"], {"/": status})

    paths = await found(site)

    assert paths == ["/changelog", "/docs"]


async def test_discover_keeps_the_listed_pages_when_the_site_stops_answering():
    sitemap = sitemap_site(["/docs"])
    calls = 0

    def flaky(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        if request.url.path in ("/", "/pricing", "/features", "/blog", "/about"):
            raise httpx.ConnectError("refused")
        calls += 1
        return sitemap(request)

    assert await found(flaky) == ["/docs"]
    assert calls


async def test_discover_well_known_pages_found_beside_a_listing_are_not_guesses():
    """R-DIS-6: a search with a listing may replace the saved pages."""
    site, _ = listed_and_answering(["/docs"], {"/pricing": 200})

    pages = await make_discovery(site).discover("https://grey.com")

    assert pages.guessed is False


async def test_discover_does_not_save_or_request_an_llms_txt_page_robots_txt_forbids():
    """R-DIS-12 for the llms.txt step."""
    requested: list[str] = []
    llms = llms_site("- [Pricing](https://grey.com/pricing)\n- [Docs](/docs)\n")

    def site(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /pricing\n")
        return llms(request)

    paths = await found(site)

    assert paths == ["/docs"]
    assert "/pricing" not in requested


async def test_discover_obeys_the_robots_txt_of_another_host_a_sitemap_lists():
    """R-DIS-12: each host has its own rules, and a listed subdomain is a host."""
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        "<url><loc>https://grey.com/pricing</loc></url>"
        "<url><loc>https://docs.grey.com/guide/private</loc></url>"
        "<url><loc>https://docs.grey.com/guide/public</loc></url>"
        "</urlset>"
    )
    requested: list[tuple[str, str]] = []

    def site(request: httpx.Request) -> httpx.Response:
        # The transport connects to the checked address, so the name is the header.
        host, path = request.headers["host"], request.url.path
        requested.append((host, path))
        if (host, path) == ("docs.grey.com", "/robots.txt"):
            return httpx.Response(200, text="User-agent: *\nDisallow: /guide/private\n")
        if (host, path) == ("grey.com", "/sitemap.xml"):
            return httpx.Response(200, text=sitemap)
        return httpx.Response(404)

    pages = await make_discovery(site).discover("https://grey.com")

    urls = [url for url, _ in pages]
    assert "https://docs.grey.com/guide/public" in urls
    assert "https://docs.grey.com/guide/private" not in urls
    assert ("docs.grey.com", "/guide/private") not in requested


# 014.1: only pages of the competitor's own website (R-SIT-5 to 7)


@pytest.mark.parametrize(
    "url",
    [
        "https://grey.com/pricing",
        "http://grey.com",
        "https://www.grey.com/pricing",
        "https://docs.grey.com/start",
        "https://a.b.grey.com/x",
        "https://GREY.com:8443/pricing",
    ],
)
def test_own_pages_keeps_the_site_and_its_subdomains(url: str):
    from src.competitors.pipes import own_pages

    assert list(own_pages([url], "https://grey.com")) == [url]


@pytest.mark.parametrize(
    "url",
    [
        "https://raenest.com/pricing",
        "https://notgrey.com/pricing",  # ends with the same letters, not a subdomain
        "https://grey.com.evil.test/pricing",
        "https://evil.test/grey.com",
        "https://grey.com@evil.test/pricing",  # the real host is after the @
        "https://evil.test/?u=https://grey.com",
        "https://93.184.216.34/pricing",
        "/pricing",
        "not a url",
    ],
)
def test_own_pages_leaves_out_other_websites(url: str):
    from src.competitors.pipes import own_pages

    assert list(own_pages([url], "https://grey.com")) == []


def test_own_pages_accepts_the_bare_domain_when_the_site_is_given_with_www():
    from src.competitors.pipes import own_pages

    urls = ["https://grey.com/a", "https://www.grey.com/b", "https://docs.grey.com/c"]

    assert list(own_pages(urls, "https://www.grey.com")) == urls


def multi_host_site(sitemap_urls: list[str], llms: str | None = None):
    """The sitemap and llms.txt of grey.com, and what each host was asked."""
    entries = "".join(f"<url><loc>{u}</loc></url>" for u in sitemap_urls)
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{entries}</urlset>"
    )
    asked: list[tuple[str, str]] = []

    def site(request: httpx.Request) -> httpx.Response:
        # The transport connects to the checked address, so the name is the header.
        host, path = request.headers["host"], request.url.path
        asked.append((host, path))
        if path == "/sitemap.xml" and sitemap_urls:
            return httpx.Response(200, text=sitemap)
        if path == "/llms.txt" and llms:
            return httpx.Response(200, text=llms)
        return httpx.Response(404)

    return site, asked


async def test_discover_saves_pages_of_the_site_and_its_subdomains_only():
    """AC-SIT-6: the other domain is not contacted at all."""
    site, asked = multi_host_site(
        [
            "https://grey.com/pricing",
            "https://www.grey.com/features",
            "https://docs.grey.com/start",
            "https://raenest.com/pricing",
        ]
    )

    pages = await make_discovery(site).discover("https://grey.com")

    urls = [url for url, _ in pages]
    assert sorted(urls) == [
        "https://docs.grey.com/start",
        "https://grey.com/pricing",
        "https://www.grey.com/features",
    ]
    assert "raenest.com" not in {host for host, _ in asked}


async def test_discover_accepts_pages_of_the_bare_domain_for_a_site_given_with_www():
    """AC-SIT-7."""
    site, _ = multi_host_site(
        [
            "https://grey.com/pricing",
            "https://docs.grey.com/start",
            "https://www.grey.com/features",
        ]
    )

    pages = await make_discovery(site).discover("https://www.grey.com")

    assert len(pages) == 3


async def test_discover_a_rebranded_sites_list_of_the_new_domain_is_not_saved():
    """The real case: groovehq.com lists helply.com, its new owner."""
    site, asked = multi_host_site(
        ["https://grey.com/", "https://grey.com/pricing", "https://raenest.com/"]
    )

    urls = [url for url, _ in await make_discovery(site).discover("https://grey.com")]

    assert urls == ["https://grey.com/", "https://grey.com/pricing"]
    assert "raenest.com" not in {host for host, _ in asked}


async def test_discover_sitemap_of_only_another_domain_falls_through_to_llms_txt():
    """AC-SIT-8, R-SIT-7."""
    site, asked = multi_host_site(
        ["https://raenest.com/pricing", "https://raenest.com/features"],
        llms="https://grey.com/docs\nhttps://raenest.com/blog\n",
    )

    pages = await make_discovery(site).discover("https://grey.com")

    assert [url for url, _ in pages if "docs" in url] == ["https://grey.com/docs"]
    assert all("raenest.com" not in url for url, _ in pages)
    assert "raenest.com" not in {host for host, _ in asked}


async def test_discover_listings_of_only_another_domain_fall_through_to_common_paths():
    """AC-SIT-8: neither list has a page of the site."""

    def site(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/sitemap.xml":
            return httpx.Response(
                200,
                text=(
                    '<?xml version="1.0"?><urlset xmlns='
                    '"http://www.sitemaps.org/schemas/sitemap/0.9">'
                    "<url><loc>https://raenest.com/pricing</loc></url></urlset>"
                ),
            )
        if path == "/llms.txt":
            return httpx.Response(200, text="https://raenest.com/docs\n")
        return httpx.Response(200 if path in ("/", "/pricing") else 404)

    pages = await make_discovery(site).discover("https://grey.com")

    assert [url for url, _ in pages] == ["https://grey.com", "https://grey.com/pricing"]
    assert pages.guessed is True


# 014.2: a site that answers every address does not "have" the common paths (R-SIT-1 to 4)

MADE_UP = "no-such-page"


def answers_everything(request: httpx.Request) -> httpx.Response:
    """A single-page app: every address, even /sitemap.xml, gets the app."""
    return httpx.Response(200, text="<!doctype html><title>App</title>")


async def test_discover_site_that_answers_every_address_saves_only_its_home_page():
    """AC-SIT-1: usesupportiq.com, as seen on 2026-12-20."""
    pages = await make_discovery(answers_everything).discover("https://grey.com")

    assert [url for url, _ in pages] == ["https://grey.com"]
    assert pages.guessed is True


async def test_discover_site_that_answers_every_address_still_saves_what_it_lists():
    """AC-SIT-2, R-SIT-3: a site's own list is believed."""
    sitemap = sitemap_site(["/pricing"])

    def site(request: httpx.Request) -> httpx.Response:
        listed = sitemap(request)
        return listed if listed.status_code == 200 else answers_everything(request)

    pages = await make_discovery(site).discover("https://grey.com")

    assert [url for url, _ in pages] == ["https://grey.com", "https://grey.com/pricing"]
    assert pages.guessed is False


async def test_discover_site_where_only_pricing_exists_saves_home_and_pricing():
    """AC-SIT-3."""
    site, _ = answering({"/": 200, "/pricing": 200})

    pages = await make_discovery(site).discover("https://grey.com")

    assert [url for url, _ in pages] == ["https://grey.com", "https://grey.com/pricing"]


async def test_discover_site_that_redirects_unknown_addresses_home_saves_only_home():
    """AC-SIT-4, R-SIT-2."""

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(200, text="Home")
        return httpx.Response(302, headers={"location": "https://grey.com/"})

    pages = await make_discovery(site).discover("https://grey.com")

    assert [url for url, _ in pages] == ["https://grey.com"]


async def test_discover_judges_common_paths_as_before_when_the_made_up_address_fails():
    """AC-SIT-5, R-SIT-4."""

    def site(request: httpx.Request) -> httpx.Response:
        if MADE_UP in request.url.path:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200 if request.url.path in ("/", "/pricing") else 404)

    pages = await make_discovery(site).discover("https://grey.com")

    assert [url for url, _ in pages] == ["https://grey.com", "https://grey.com/pricing"]


async def test_discover_asks_for_one_different_made_up_address_a_search():
    asked: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        if MADE_UP in request.url.path:
            asked.append(request.url.path)
        return httpx.Response(200 if request.url.path in ("/", "/pricing") else 404)

    await make_discovery(site).discover("https://grey.com")
    await make_discovery(site).discover("https://grey.com")

    assert len(asked) == 2 and asked[0] != asked[1]


async def test_discover_does_not_ask_for_a_made_up_address_robots_txt_forbids():
    asked: list[str] = []

    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /arcip-\n")
        if "arcip-" in request.url.path:
            asked.append(request.url.path)
        return httpx.Response(200 if request.url.path in ("/", "/pricing") else 404)

    pages = await make_discovery(site).discover("https://grey.com")

    assert asked == []
    assert [url for url, _ in pages] == ["https://grey.com", "https://grey.com/pricing"]
