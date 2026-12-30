"""The Firecrawl backup spends one-time credits, so every use is counted."""

import json

import httpx
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from src.config import settings
from src.providers.firecrawl_client import CREDITS_KEY, FirecrawlClient

URL = "https://acme.example/pricing"


@pytest.fixture(autouse=True)
def api_key(monkeypatch):
    monkeypatch.setattr(settings, "FIRECRAWL_API_KEY", "fc-test")


def document(markdown="# Pricing", status=200) -> httpx.Response:
    data = {"markdown": markdown, "metadata": {"statusCode": status}}
    return httpx.Response(200, json={"success": True, "data": data})


def firecrawl(redis, reply) -> tuple[FirecrawlClient, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if isinstance(reply, Exception):
            raise reply
        return reply

    return FirecrawlClient(redis, httpx.MockTransport(handle)), requests


async def used(redis) -> int:
    return int(await redis.get(CREDITS_KEY) or 0)


async def test_scrape_returns_markdown_and_records_the_credit(redis_client):
    client, requests = firecrawl(redis_client, document())

    assert await client.scrape(URL) == "# Pricing"
    assert await used(redis_client) == 1
    [request] = requests
    assert str(request.url) == "https://api.firecrawl.dev/v2/scrape"
    assert request.headers["authorization"] == "Bearer fc-test"
    assert json.loads(request.content) == {
        "url": URL,
        "formats": ["markdown"],
        "onlyMainContent": True,
        "parsers": [],
    }


async def test_scrape_stops_at_the_configured_limit(redis_client, monkeypatch):
    monkeypatch.setattr(settings, "FIRECRAWL_CREDIT_LIMIT", 1)
    client, requests = firecrawl(redis_client, document())

    assert await client.scrape(URL) == "# Pricing"
    assert await client.scrape(URL) is None
    assert len(requests) == 1
    assert await used(redis_client) == 1


async def test_scrape_error_page_is_dropped_but_still_costs_a_credit(redis_client):
    client, _ = firecrawl(redis_client, document("Not found", status=404))

    assert await client.scrape(URL) is None
    assert await used(redis_client) == 1


@pytest.mark.parametrize("status", [402, 429, 500])
async def test_scrape_api_error_returns_none_and_costs_nothing(redis_client, status):
    client, requests = firecrawl(redis_client, httpx.Response(status))

    assert await client.scrape(URL) is None
    assert len(requests) == 1
    assert await used(redis_client) == 0


@pytest.mark.parametrize(
    "reply",
    [httpx.ReadTimeout("slow"), httpx.Response(200, text="not json")],
    ids=["timeout", "unreadable"],
)
async def test_scrape_unknown_outcome_keeps_the_credit_counted(redis_client, reply):
    client, _ = firecrawl(redis_client, reply)

    assert await client.scrape(URL) is None
    assert await used(redis_client) == 1


async def test_scrape_without_api_key_makes_no_request(redis_client, monkeypatch):
    monkeypatch.setattr(settings, "FIRECRAWL_API_KEY", "")
    client, requests = firecrawl(redis_client, document())

    assert await client.scrape(URL) is None
    assert requests == []


async def test_scrape_when_credits_cannot_be_counted_makes_no_request():
    class BrokenRedis:
        async def incr(self, key):
            raise RedisConnectionError("down")

    client, requests = firecrawl(BrokenRedis(), document())

    assert await client.scrape(URL) is None
    assert requests == []
