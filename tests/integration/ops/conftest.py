"""`src` is imported inside functions: this file can load before the test settings."""

import pytest


@pytest.fixture(autouse=True)
def app_setup() -> None:
    """The models and the logging processors the app starts with."""
    import src.db.models  # noqa: F401
    from src.custom_logging import setup_logging

    setup_logging()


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


@pytest.fixture
def sentry_events():
    """The events Sentry would send, with Sentry set up as the app does it."""
    import sentry_sdk

    from src.monitoring import configure_sentry

    events: list[dict] = []

    def keep(event: dict, _hint: dict) -> None:
        events.append(event)  # returning None sends nothing

    configure_sentry(
        "https://key@sentry.invalid/1",
        before_send=keep,
        before_send_transaction=lambda *_: None,
    )
    yield events
    sentry_sdk.get_client().close(timeout=0)
    sentry_sdk.get_global_scope().set_client(None)
