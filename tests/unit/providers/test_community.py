"""R-PIP-4: Hacker News and Bluesky posts about a competitor."""

import asyncio

import httpx
import pytest

from src.exceptions import ServiceError
from src.providers.community import BlueskySource, HackerNewsSource

HN_HITS = [
    {
        "objectID": "11",
        "_tags": ["comment"],
        "story_title": "Pricing changes",
        "comment_text": "We left Acme &amp; moved on.<p>Support was <i>slow</i>.",
    },
    {
        "objectID": "12",
        "_tags": ["story"],
        "title": "Acme raises prices",
        "points": 40,
        "num_comments": 7,
        "url": "https://elsewhere.example/post",
    },
    {"objectID": "13", "_tags": ["story"], "title": "An unrelated story"},
]

BSKY_POSTS = [
    {
        "uri": "at://did:plc:abc123/app.bsky.feed.post/3kxyz",
        "author": {"did": "did:plc:abc123", "handle": "jane.example"},
        "likeCount": 5,
        "record": {"text": "Acme doubled its price. @sam.bsky.social look"},
    },
    {
        "uri": "at://did:plc:def/app.bsky.feed.post/3kaaa",
        "author": {"did": "did:plc:def", "handle": "bob.example"},
        "record": {"text": "Nothing to do with it"},
    },
]


def source(cls, reply):
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return cls(httpx.MockTransport(handle)), requests


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    from src.providers.community import CommunityClient

    monkeypatch.setattr(
        CommunityClient._get.retry, "sleep", lambda seconds: asyncio.sleep(0)
    )


async def test_hacker_news_search_returns_posts_naming_the_competitor():
    client, [*_] = source(HackerNewsSource, httpx.Response(200, json={"hits": HN_HITS}))

    posts = await client.search("Acme", limit=5)

    assert [post.url for post in posts] == [
        "https://news.ycombinator.com/item?id=11",
        "https://news.ycombinator.com/item?id=12",
    ]
    assert "We left Acme & moved on.\nSupport was slow." in posts[0].text
    assert "Pricing changes" in posts[0].text
    assert "40 points, 7 comments" in posts[1].text


async def test_hacker_news_search_asks_for_the_exact_recent_name():
    client, requests = source(HackerNewsSource, httpx.Response(200, json={"hits": []}))

    assert await client.search("Acme", limit=3) == []

    params = requests[0].url.params
    assert requests[0].url.host == "hn.algolia.com"
    assert params["query"] == '"Acme"'
    assert params["advancedSyntax"] == "true"
    assert params["numericFilters"].startswith("created_at_i>")


async def test_bluesky_search_returns_posts_without_author_names():
    client, requests = source(
        BlueskySource, httpx.Response(200, json={"posts": BSKY_POSTS})
    )

    [post] = await client.search("Acme", limit=5)

    assert requests[0].url.host == "api.bsky.app"
    assert post.url == "https://bsky.app/profile/did:plc:abc123/post/3kxyz"
    assert "Acme doubled its price." in post.text
    assert "5 likes" in post.text
    assert "jane" not in post.text + post.url


@pytest.mark.parametrize("cls", [HackerNewsSource, BlueskySource])
async def test_search_keeps_at_most_the_limit(cls):
    body = {
        "hits": [{**HN_HITS[0], "objectID": str(n)} for n in range(9)],
        "posts": [
            {**BSKY_POSTS[0], "uri": f"at://did:plc:a/app.bsky.feed.post/{n}"}
            for n in range(9)
        ],
    }
    client, _ = source(cls, httpx.Response(200, json=body))

    assert len(await client.search("Acme", limit=2)) == 2


@pytest.mark.parametrize("cls", [HackerNewsSource, BlueskySource])
@pytest.mark.parametrize(
    ("reply", "attempts"),
    [
        (httpx.Response(403), 1),
        (httpx.Response(503), 2),
        (httpx.ConnectError("down"), 2),
        (httpx.Response(200, text="<html>"), 1),
        (httpx.Response(200, json={"unexpected": True}), 1),
        (httpx.Response(200, json={"hits": [None], "posts": [None]}), 1),
    ],
    ids=["refused", "server-error", "unreachable", "not-json", "shape", "bad-item"],
)
async def test_search_failure_raises_service_error(cls, reply, attempts):
    client, requests = source(cls, reply)

    with pytest.raises(ServiceError):
        await client.search("Acme", limit=3)

    assert len(requests) == attempts


@pytest.mark.parametrize(
    ("name", "text", "matches"),
    [
        ("Notion", "Notion raised its price", True),
        ("Notion", "NOTION is down", True),
        ("Notion", "The notion that prices only rise", False),
        ("monday.com", "Monday.com added a free tier", True),
        ("eBay", "eBay changed its fees", True),
    ],
)
async def test_search_matches_a_brand_not_an_ordinary_word(name, text, matches):
    hit = {"objectID": "1", "_tags": ["comment"], "comment_text": text}
    client, _ = source(HackerNewsSource, httpx.Response(200, json={"hits": [hit]}))

    assert bool(await client.search(name, limit=3)) is matches
