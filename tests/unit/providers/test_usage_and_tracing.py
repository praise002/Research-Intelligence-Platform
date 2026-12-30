"""R-PIP-10: every model call is totalled, and runs can be traced."""

import asyncio
import os

import pytest

from src.config import settings
from src.providers.llm_client import LLMClient
from src.providers.usage import measure_usage, record_usage
from src.tracing import configure_tracing
from tests.unit.providers.test_llm_client import completion, replying


async def test_measure_usage_totals_model_calls_made_concurrently(monkeypatch):
    monkeypatch.setattr(settings, "SYNTHESIS_MODEL", "priced-model")
    monkeypatch.setattr(settings, "LLM_PRICES", {"priced-model": (1.0, 10.0)})
    client = LLMClient()
    replying(client, completion("report"))

    with measure_usage() as usage:
        await asyncio.gather(
            client.call_synthesis("s", "a"), client.call_synthesis("s", "b")
        )

    assert (usage.calls, usage.input_tokens, usage.output_tokens) == (2, 2000, 400)
    assert usage.cost_usd == pytest.approx(0.006)


def test_measure_usage_counts_calls_without_a_price():
    with measure_usage() as usage:
        record_usage("x", input_tokens=5, output_tokens=1, cost_usd=None)

    assert (usage.calls, usage.unpriced_calls, usage.cost_usd) == (1, 1, 0.0)


def test_record_usage_outside_a_measurement_does_nothing():
    record_usage("x", input_tokens=5, output_tokens=1, cost_usd=1.0)


@pytest.mark.parametrize(
    ("enabled", "key", "traced"),
    [(True, "ls-key", True), (True, "", False), (False, "ls-key", False)],
)
def test_configure_tracing_needs_the_switch_and_a_key(
    monkeypatch, enabled, key, traced
):
    for name in (
        "LANGSMITH_TRACING",
        "LANGCHAIN_TRACING_V2",
        "LANGSMITH_API_KEY",
        "LANGSMITH_PROJECT",
    ):
        monkeypatch.setenv(name, "")  # so the test's changes are undone
        monkeypatch.delenv(name)
    monkeypatch.setattr(settings, "LANGCHAIN_TRACING_V2", enabled)
    monkeypatch.setattr(settings, "LANGCHAIN_API_KEY", key)

    assert configure_tracing() is traced
    assert (os.environ.get("LANGSMITH_TRACING") == "true") is traced
    if traced:
        assert os.environ["LANGSMITH_API_KEY"] == "ls-key"
        assert os.environ["LANGSMITH_PROJECT"] == settings.LANGCHAIN_PROJECT
