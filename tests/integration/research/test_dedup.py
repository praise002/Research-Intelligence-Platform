"""R-PIP-6 and AC-PIP-4: near-identical sources count once, using pgvector."""

import uuid

import pytest

from src.exceptions import ServiceError
from src.research.dedup import VectorDeduplicator
from tests.integration.research.conftest import FakeEmbedder

# Cosine similarity to (1, 0): "copy" 0.995, "related" 0.8
DIRECTIONS = {
    "original": (1.0, 0.0),
    "copy": (1.0, 0.1),
    "related": (0.8, 0.6),
    "other": (0.0, 1.0),
}


def sources(*contents: str) -> list[dict]:
    return [
        {
            "url": f"https://site.example/{content}",
            "source_type": "website",
            "content": content,
            "credibility_score": 0.6,
            "summary": "",
        }
        for content in contents
    ]


def contents(found: list[dict]) -> list[str]:
    return [source["content"] for source in found]


async def test_unique_near_identical_sources_count_once(session_factory):
    deduplicator = VectorDeduplicator(FakeEmbedder(DIRECTIONS), session_factory)

    found = await deduplicator.unique(
        uuid.uuid4(), sources("original", "copy", "related", "other")
    )

    assert contents(found) == ["original", "related", "other"]


async def test_unique_remembers_earlier_rounds_of_the_same_run(session_factory):
    deduplicator = VectorDeduplicator(FakeEmbedder(DIRECTIONS), session_factory)
    run, other_run = uuid.uuid4(), uuid.uuid4()
    await deduplicator.unique(run, sources("original"))

    assert await deduplicator.unique(run, sources("copy")) == []
    assert contents(await deduplicator.unique(other_run, sources("copy"))) == ["copy"]


async def test_unique_without_sources_makes_no_call(session_factory):
    embedder = FakeEmbedder()

    assert (
        await VectorDeduplicator(embedder, session_factory).unique(uuid.uuid4(), [])
        == []
    )
    assert embedder.calls == []


async def test_unique_embedding_failure_raises_service_error(session_factory):
    embedder = FakeEmbedder()
    embedder.error = ServiceError("Embeddings are unavailable")

    with pytest.raises(ServiceError):
        await VectorDeduplicator(embedder, session_factory).unique(
            uuid.uuid4(), sources("original")
        )
