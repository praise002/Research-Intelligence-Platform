"""LangSmith tracing, switched on from settings (R-PIP-10)."""

import os

from src.config import settings


def tracing_enabled() -> bool:
    return bool(settings.LANGCHAIN_TRACING_V2 and settings.LANGCHAIN_API_KEY)


def configure_tracing() -> bool:
    """
    LangSmith reads the process environment, which `.env` does not fill. Call
    before anything is traced. Returns whether tracing is on.
    """
    if not tracing_enabled():
        return False
    os.environ.update(
        LANGSMITH_TRACING="true",
        LANGCHAIN_TRACING_V2="true",  # read first, so it must agree
        LANGSMITH_API_KEY=settings.LANGCHAIN_API_KEY,
        LANGSMITH_PROJECT=settings.LANGCHAIN_PROJECT,
    )
    return True
