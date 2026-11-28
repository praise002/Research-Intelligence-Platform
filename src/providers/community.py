"""
What people say about a competitor on Hacker News and Bluesky (R-PIP-4). Both
APIs are free and need no key.

Posts are untrusted: they must pass the input guards before any model sees them.
Author names are never taken.
"""

import html
import re
import time
from abc import ABC, abstractmethod

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from src.agent.clients import CommunityPost
from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError

log = get_logger(__name__)

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
MAX_AGE_SECONDS = 365 * 24 * 60 * 60
# Asked for beyond the limit, because posts that miss the name are dropped.
OVERFETCH = 4
_BREAKS = re.compile(r"<\s*(?:p|br|pre)\b[^>]*>", re.IGNORECASE)
_TAGS = re.compile(r"<[^>]+>")


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in RETRYABLE_STATUS_CODES
    return isinstance(exc, httpx.TransportError)


def _plain_text(markup: str) -> str:
    return html.unescape(_TAGS.sub("", _BREAKS.sub("\n", markup)))


def _names(competitor_name: str, text: str) -> bool:
    """
    A capitalised name must appear capitalised, so "Notion" does not match "the
    notion". A name typed in lower case matches any capitalisation.
    """
    forms = {competitor_name, competitor_name.upper()}
    if competitor_name[:1].isupper() or competitor_name != competitor_name.lower():
        pattern = "|".join(map(re.escape, forms))
        flags = 0
    else:
        pattern, flags = re.escape(competitor_name), re.IGNORECASE
    return re.search(rf"(?<!\w)(?:{pattern})(?!\w)", text, flags) is not None


class CommunityClient(ABC):
    name: str
    base_url: str

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={"User-Agent": settings.CRAWLER_USER_AGENT},
            timeout=settings.COMMUNITY_TIMEOUT,
            transport=transport,
        )

    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception(_is_retryable),
        reraise=True,
    )
    async def _get(self, path: str, params: dict) -> dict:
        response = await self.client.get(path, params=params)
        response.raise_for_status()
        return response.json()

    async def search(self, competitor_name: str, limit: int) -> list[CommunityPost]:
        """Recent posts that name the competitor, most relevant first."""
        try:
            posts = await self._search(competitor_name, limit * OVERFETCH)
        except (
            httpx.HTTPError,
            ValueError,  # not JSON
            KeyError,
            TypeError,
            AttributeError,  # not the expected shape
        ) as exc:
            log.warning("community.search.failed", source=self.name, error=str(exc))
            raise ServiceError(f"{self.name} is unavailable") from exc
        return [post for post in posts if _names(competitor_name, post.text)][:limit]

    @abstractmethod
    async def _search(
        self, competitor_name: str, count: int
    ) -> list[CommunityPost]: ...

    async def close(self) -> None:
        await self.client.aclose()


class HackerNewsSource(CommunityClient):
    name = "Hacker News"
    base_url = "https://hn.algolia.com/api/v1"

    async def _search(self, competitor_name: str, count: int) -> list[CommunityPost]:
        data = await self._get(
            "/search",
            {
                "query": f'"{competitor_name.replace(chr(34), "")}"',
                "tags": "(story,comment)",
                "advancedSyntax": "true",  # makes the quotes mean "exactly this"
                "typoTolerance": "false",
                "numericFilters": f"created_at_i>{int(time.time()) - MAX_AGE_SECONDS}",
                "hitsPerPage": count,
            },
        )
        return [self._post(hit) for hit in data["hits"]]

    def _post(self, hit: dict) -> CommunityPost:
        if "comment" in hit.get("_tags", []):
            text = (
                f"Hacker News comment, story: {hit.get('story_title') or 'untitled'}\n"
                f"{_plain_text(hit.get('comment_text') or '')}"
            )
        else:
            text = (
                f"Hacker News story: {hit.get('title') or 'untitled'}\n"
                f"{hit.get('points') or 0} points, "
                f"{hit.get('num_comments') or 0} comments\n"
                f"{_plain_text(hit.get('story_text') or '')}"
            )
        return CommunityPost(
            url=f"https://news.ycombinator.com/item?id={hit['objectID']}", text=text
        )


class BlueskySource(CommunityClient):
    name = "Bluesky"
    # public.api.bsky.app refuses searches (403, checked 2026-11-28).
    base_url = "https://api.bsky.app/xrpc"

    async def _search(self, competitor_name: str, count: int) -> list[CommunityPost]:
        since = time.gmtime(time.time() - MAX_AGE_SECONDS)
        data = await self._get(
            "/app.bsky.feed.searchPosts",
            {
                "q": f'"{competitor_name.replace(chr(34), "")}"',
                "sort": "top",
                "lang": "en",
                "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", since),
                "limit": min(count, 100),
            },
        )
        return [self._post(post) for post in data["posts"]]

    def _post(self, post: dict) -> CommunityPost:
        # at://<did>/app.bsky.feed.post/<key>; the did names no person.
        did, _, key = post["uri"].removeprefix("at://").split("/")
        return CommunityPost(
            url=f"https://bsky.app/profile/{did}/post/{key}",
            text=(
                f"Bluesky post, {post.get('likeCount') or 0} likes\n"
                f"{post['record']['text']}"
            ),
        )
