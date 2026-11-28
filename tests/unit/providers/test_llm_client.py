import asyncio

import httpx
import pytest
from openai import APIStatusError, APITimeoutError, BadRequestError

from src.config import settings
from src.exceptions import AgentError
from src.providers.llm_client import LLMClient

REQUEST = httpx.Request("POST", "http://llm.test")


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(
        LLMClient._call.retry, "sleep", lambda seconds: asyncio.sleep(0)
    )


def failing(client: LLMClient, error: Exception) -> list[str]:
    models: list[str] = []

    async def create(**kwargs):
        models.append(kwargs["model"])
        raise error

    client.clients["openai"].chat.completions.create = create
    client.clients["gemini"].chat.completions.create = create
    return models


async def test_call_bad_request_makes_one_attempt(no_wait):
    client = LLMClient()
    error = BadRequestError(
        "bad", response=httpx.Response(400, request=REQUEST), body=None
    )
    models = failing(client, error)

    with pytest.raises(AgentError):
        await client.call_synthesis("system", "sources")

    assert len(models) == 1


@pytest.mark.parametrize(
    "error",
    [
        APITimeoutError(request=REQUEST),
        APIStatusError(
            "down", response=httpx.Response(503, request=REQUEST), body=None
        ),
    ],
)
async def test_call_transient_error_retries_then_falls_back(no_wait, error):
    client = LLMClient()
    models = failing(client, error)

    with pytest.raises(AgentError):
        await client.call_synthesis("system", "sources")

    assert models == [settings.SYNTHESIS_MODEL] * 3 + [settings.FALLBACK_MODEL] * 3


def test_llm_client_has_no_hidden_retries_and_uses_timeout():
    client = LLMClient()

    for api in client.clients.values():
        assert api.max_retries == 0
        assert api.timeout == settings.LLM_TIMEOUT


def test_client_for_role_follows_configured_provider(monkeypatch):
    monkeypatch.setattr(settings, "EVALUATOR_PROVIDER", "openai")
    client = LLMClient()

    assert client.client_for("evaluator") is client.clients["openai"]
