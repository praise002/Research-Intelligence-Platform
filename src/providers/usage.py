"""
The tokens and cost of every model call made while one thing runs (R-PIP-10),
and its searches and Firecrawl credits. Calls report here; a caller that wants a
total opens `measure_usage()`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    unpriced_calls: int = 0  # not included in cost_usd
    search_calls: int = 0  # not priced
    firecrawl_credits: int = 0  # not priced


# Tasks started inside a measurement inherit it and add to the same total.
_current: ContextVar[Usage | None] = ContextVar("usage", default=None)


@contextmanager
def measure_usage() -> Iterator[Usage]:
    usage = Usage()
    token = _current.set(usage)
    try:
        yield usage
    finally:
        _current.reset(token)


def record_usage(
    role: str,
    *,
    input_tokens: int | None,
    output_tokens: int | None,
    cost_usd: float | None,
) -> None:
    usage = _current.get()
    if usage is None:
        return
    usage.calls += 1
    usage.input_tokens += input_tokens or 0
    usage.output_tokens += output_tokens or 0
    if cost_usd is None:
        usage.unpriced_calls += 1
    else:
        usage.cost_usd += cost_usd


def record_search() -> None:
    """One search the provider answered, which it bills."""
    if usage := _current.get():
        usage.search_calls += 1


def record_firecrawl_credit() -> None:
    if usage := _current.get():
        usage.firecrawl_credits += 1
