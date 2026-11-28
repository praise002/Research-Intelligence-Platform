"""
Near-identical sources count once (R-PIP-6, D12): each source's embedding is
compared, with pgvector, to those the run has already kept.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import SQLAlchemyError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.agent.clients import Embedder
from src.agent.state import Source
from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.research.models import SourceEmbedding
from src.research.repository import SourceEmbeddingRepository

log = get_logger(__name__)

SessionFactory = Callable[[], AsyncSession]
RETENTION = timedelta(days=1)  # far longer than any run


class VectorDeduplicator:
    """
    Runs outside a request, so it takes a session factory and owns each
    transaction.
    """

    def __init__(
        self,
        embedder: Embedder,
        session_factory: SessionFactory,
        repo: SourceEmbeddingRepository | None = None,
    ) -> None:
        self.embedder = embedder
        self.session_factory = session_factory
        self.repo = repo or SourceEmbeddingRepository()

    async def unique(self, run_id: uuid.UUID, sources: list[Source]) -> list[Source]:
        """The sources that repeat nothing kept before. The first one wins."""
        if not sources:
            return []
        embeddings = await self.embedder.embed([s["content"] for s in sources])
        kept: list[Source] = []
        try:
            async with self.session_factory() as session:
                await self.repo.delete_older_than(
                    datetime.now(UTC) - RETENTION, session
                )
                for source, embedding in zip(sources, embeddings, strict=True):
                    similarity = await self.repo.nearest_similarity(
                        run_id, source["url"], embedding, session
                    )
                    if (
                        similarity is not None
                        and similarity >= settings.SOURCE_DEDUP_THRESHOLD
                    ):
                        log.info("research.source.duplicate", url=source["url"])
                        continue
                    await self.repo.add(
                        SourceEmbedding(
                            run_id=run_id, url=source["url"], embedding=embedding
                        ),
                        session,
                    )
                    kept.append(source)
                await session.commit()
        except (SQLAlchemyError, OSError) as exc:
            log.error("research.dedup.failed", error=str(exc))
            raise ServiceError("The duplicate check is unavailable") from exc
        return kept
