"""
Ranking a competitor's pages by their address (R-PIP-12). Plain rules, no model.
"""

import heapq
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from src.competitors.constants import (
    EXCLUDED_HOST_LABELS,
    EXCLUDED_SEGMENTS,
    LANGUAGE_CODES,
    NEWS_SEGMENTS,
    PRICING_SEGMENTS,
    PRODUCT_SEGMENTS,
)
from src.competitors.enums import DiscoveryStatus
from src.config import settings

# Lower is better
PRICING_TIER, PRODUCT_TIER, NEWS_TIER, OTHER_TIER = range(4)
PAGE_SUFFIXES = (".html", ".htm", ".php", ".aspx")


def _bare_host(url: str) -> str:
    """The host in lower case without a leading "www."; empty if there is none."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:  # such as an unclosed IPv6 bracket
        return ""
    return host.lower().removeprefix("www.")


def same_website(first: str, second: str) -> bool:
    """
    Whether two addresses are the same site: the host decides, ignoring
    capitals, a leading "www." and the scheme, path and port.
    """
    return _bare_host(first) == _bare_host(second)


def own_pages(urls: Iterable[str], base_url: str) -> Iterator[str]:
    """
    The addresses on the competitor's own website: its host or a subdomain of
    it, so "notgrey.com" and "grey.com.evil.test" are not "grey.com" (R-SIT-5).
    """
    site = _bare_host(base_url)
    if not site:
        return
    for url in urls:
        host = _bare_host(url)
        if host == site or host.endswith(f".{site}"):
            yield url


def _segments(path: str) -> list[str]:
    segments = [part for part in path.lower().split("/") if part]
    if segments:
        for suffix in PAGE_SUFFIXES:
            segments[-1] = segments[-1].removesuffix(suffix)
    return segments


def _split_language(segments: list[str]) -> tuple[str | None, list[str]]:
    """("de", [...]) for /de/... or /zh-hant-tw/...; (None, segments) otherwise."""
    if segments:
        code, *rest = segments[0].replace("_", "-").split("-")
        # A script or region is 2 to 4 characters: "id-verification" is a page.
        if code in LANGUAGE_CODES and all(2 <= len(part) <= 4 for part in rest):
            return code, segments[1:]
    return None, segments


def is_other_language(url: str) -> bool:
    """Whether the address is filed under a language other than English."""
    language, _ = _split_language(_segments(urlsplit(url).path))
    return language not in (None, "en")


def _tier(segments: list[str]) -> int:
    """The first section named in the path decides."""
    for segment in segments:
        if segment in PRICING_SEGMENTS:
            return PRICING_TIER
        if segment in PRODUCT_SEGMENTS:
            return PRICING_TIER if segments[-1] in PRICING_SEGMENTS else PRODUCT_TIER
        if segment in NEWS_SEGMENTS:
            return NEWS_TIER
    return OTHER_TIER


def rank_page(url: str, site_host: str) -> tuple[bool, int, int] | None:
    """A sort key for the page, or None when it holds no intelligence."""
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    _, segments = _split_language(_segments(parts.path))
    if host.split(".")[0] in EXCLUDED_HOST_LABELS and host != site_host:
        return None
    if EXCLUDED_SEGMENTS.intersection(segments):
        return None

    is_home = host == site_host and not segments
    tier = PRICING_TIER if is_home else _tier(segments)
    # The home page comes first, then the pages nearest to it.
    depth = -1 if is_home else len(segments)
    return is_other_language(url), tier, depth


def _distinct(urls: Iterable[str]) -> Iterator[str]:
    """Without fragments, and without repeats that differ by a final slash."""
    seen: set[tuple[str, str, str]] = set()
    for url in urls:
        try:
            parts = urlsplit(url.strip())
        except ValueError:  # such as an unclosed IPv6 bracket
            continue
        key = (parts.netloc.lower(), parts.path.rstrip("/"), parts.query)
        if key not in seen:
            seen.add(key)
            yield parts._replace(fragment="").geturl()


def _identity(url: str) -> tuple[tuple, bool]:
    """
    What page this is, and whether the address is an English regional copy:
    /en-gb/pricing is the same page as /pricing. Other languages stay distinct.
    """
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    segments = _segments(parts.path)
    language, rest = _split_language(segments)
    if language == "en":
        segments = rest
    return (host, tuple(segments), parts.query), language == "en"


def rank_pages(urls: Iterable[str], base_url: str, limit: int) -> list[str]:
    """
    The `limit` most useful pages: home and pricing, then product and features,
    then changelog, news and blog, then the rest. Shallow pages come before deep
    ones and ties keep the site's own order. Pages in other languages come after
    all English ones, so translations cannot fill the list. Every URL is read,
    so a useful page listed last is kept.
    """
    site_host = (urlsplit(base_url).hostname or "").removeprefix("www.")
    # page -> (sort key, is a regional copy, position, address)
    pages: dict[tuple, tuple] = {}
    for position, url in enumerate(_distinct(urls)):
        key = rank_page(url, site_host)
        if key is None:
            continue
        page, regional = _identity(url)
        kept = pages.get(page)
        if kept is None:
            pages[page] = (key, regional, position, url)
        elif regional < kept[1]:
            pages[page] = (key, regional, kept[2], url)
    best = heapq.nsmallest(limit, pages.values(), key=lambda p: (p[0], p[2]))
    return [url for *_, url in best]


def is_searching(competitor) -> bool:
    """
    Whether a search for the competitor's pages is under way. One asked for
    DISCOVERY_STALE_MINUTES ago or longer is taken to be lost.
    """
    if competitor.discovery_status not in (
        DiscoveryStatus.pending,
        DiscoveryStatus.discovering,
    ):
        return False
    requested = competitor.discovery_requested_at
    if requested is None:  # saved before searches were timed
        return False
    age = timedelta(minutes=settings.DISCOVERY_STALE_MINUTES)
    return datetime.now(UTC) - requested < age
