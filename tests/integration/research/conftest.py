"""`src` is imported inside functions: this file can load before the test settings."""

import pytest


class FakeEmbedder:
    """Returns the vector registered for a text: a direction in two dimensions."""

    def __init__(self, directions: dict[str, tuple[float, float]] | None = None):
        self.directions = directions or {}
        self.calls: list[list[str]] = []
        self.error: Exception | None = None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        if self.error:
            raise self.error
        return [self._vector(self.directions.get(text, (1.0, 0.0))) for text in texts]

    def _vector(self, direction: tuple[float, float]) -> list[float]:
        from src.research.models import EMBEDDING_DIMENSIONS

        return [*direction, *([0.0] * (EMBEDDING_DIMENSIONS - 2))]


@pytest.fixture(autouse=True)
def registered_models() -> None:
    """Relationships need every model, which the app's database module imports."""
    import src.db.models  # noqa: F401


@pytest.fixture
def session_factory(db_connection):
    """Sessions inside the test's transaction. Use them one at a time."""
    from sqlmodel.ext.asyncio.session import AsyncSession

    def factory() -> AsyncSession:
        return AsyncSession(
            bind=db_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )

    return factory
