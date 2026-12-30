import asyncio

import httpx
import pytest

from src.config import settings
from src.exceptions import ServiceError
from src.providers.serper_client import SerperClient


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(
        SerperClient._post.retry, "sleep", lambda seconds: asyncio.sleep(0)
    )


def client_answering(status: int) -> tuple[SerperClient, list]:
    calls: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, json={"organic": []})

    return SerperClient(transport=httpx.MockTransport(handler)), calls


@pytest.mark.parametrize("status, attempts", [(400, 1), (401, 1), (429, 2), (503, 2)])
async def test_search_retries_only_transient_errors(
    no_wait, status: int, attempts: int
):
    assert settings.SERPER_RETRY_COUNT == 2
    client, calls = client_answering(status)

    with pytest.raises(ServiceError):
        await client.search("grey pricing")

    assert len(calls) == attempts


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(200, text="<html>busy</html>"),
        httpx.Response(200, json=["unexpected"]),
        httpx.Response(200, json={"organic": [None]}),
        httpx.Response(200, json={"organic": 5}),
    ],
    ids=["not-json", "not-an-object", "bad-item", "bad-list"],
)
async def test_search_unreadable_reply_raises_service_error(reply):
    client = SerperClient(httpx.MockTransport(lambda request: reply))

    with pytest.raises(ServiceError):
        await client.search("acme")
