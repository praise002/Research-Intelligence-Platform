"""D16 and R-PIP-10: embeddings, with their tokens and cost recorded."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from openai import APITimeoutError, BadRequestError
from structlog.testing import capture_logs

from src.config import settings
from src.exceptions import ServiceError
from src.providers.embedding_client import EmbeddingClient

REQUEST = httpx.Request("POST", "http://llm.test")


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(
        EmbeddingClient._create.retry, "sleep", lambda seconds: asyncio.sleep(0)
    )


def client(error: Exception | None = None):
    embeddings = EmbeddingClient()
    requests: list[dict] = []

    async def create(**kwargs):
        requests.append(kwargs)
        if error:
            raise error
        data = [
            SimpleNamespace(index=i, embedding=[float(i)])
            for i in range(len(kwargs["input"]))
        ]
        return SimpleNamespace(
            data=data[::-1], usage=SimpleNamespace(prompt_tokens=1_000_000)
        )

    embeddings.client.embeddings.create = create
    return embeddings, requests


async def test_embed_returns_vectors_in_order_and_records_cost():
    embeddings, requests = client()

    with capture_logs() as logs:
        vectors = await embeddings.embed(["a", "b"])

    assert vectors == [[0.0], [1.0]]
    assert requests == [{"model": "text-embedding-3-small", "input": ["a", "b"]}]
    [entry] = [e for e in logs if e["event"] == "llm.call.completed"]
    assert entry["role"] == "embedding"
    assert entry["input_tokens"] == 1_000_000
    assert entry["cost_usd"] == pytest.approx(0.02)


async def test_embed_cuts_long_text_to_the_model_limit():
    embeddings, requests = client()

    await embeddings.embed(["x" * 100_000])

    assert len(requests[0]["input"][0]) == settings.EMBEDDING_MAX_CHARS


@pytest.mark.parametrize(
    ("error", "attempts"),
    [
        (APITimeoutError(request=REQUEST), settings.LLM_RETRY_COUNT),
        (
            BadRequestError(
                "bad", response=httpx.Response(400, request=REQUEST), body=None
            ),
            1,
        ),
    ],
)
async def test_embed_failure_raises_service_error(error, attempts):
    embeddings, requests = client(error)

    with pytest.raises(ServiceError):
        await embeddings.embed(["a"])

    assert len(requests) == attempts
