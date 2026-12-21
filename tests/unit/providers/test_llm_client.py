import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from openai import APIStatusError, APITimeoutError, BadRequestError
from structlog.testing import capture_logs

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


QUERIES = {"web": ["a", "b"], "news": ["c"], "social": ["d", "e"]}
EVALUATION = {
    "coverage": 4,
    "accuracy": 5,
    "actionability": 3,
    "structure": 4,
    "feedback": "Add actions.",
}


def completion(content: str | None, usage=(1000, 200, 1200), finish="stop"):
    prompt, output, total = usage
    message = SimpleNamespace(content=content)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish)],
        usage=SimpleNamespace(
            prompt_tokens=prompt, completion_tokens=output, total_tokens=total
        ),
    )


def replying(client: LLMClient, *responses) -> list[dict]:
    """Each call takes the next response; the last one repeats."""
    requests: list[dict] = []

    async def create(**kwargs):
        requests.append(kwargs)
        return responses[min(len(requests), len(responses)) - 1]

    client.clients["openai"].chat.completions.create = create
    client.clients["gemini"].chat.completions.create = create
    return requests


def use_model(monkeypatch, role: str, provider: str, model: str) -> None:
    monkeypatch.setattr(settings, f"{role}_PROVIDER", provider)
    monkeypatch.setattr(settings, f"{role}_MODEL", model)


def completed(logs: list[dict]) -> list[dict]:
    return [entry for entry in logs if entry["event"] == "llm.call.completed"]


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("openai", "gpt-5.4-mini"),
        ("openai", "gpt-6.1-terra"),
        ("gemini", "gemini-3.8-flash"),
    ],
)
async def test_call_reasoning_model_omits_unsupported_parameters(
    monkeypatch, provider, model
):
    use_model(monkeypatch, "SYNTHESIS", provider, model)
    monkeypatch.setattr(settings, "SYNTHESIS_REASONING_EFFORT", "low")
    client = LLMClient()
    requests = replying(client, completion("report"))

    await client.call_synthesis("system", "sources")

    assert "max_tokens" not in requests[0]
    assert "temperature" not in requests[0]
    assert requests[0]["max_completion_tokens"] == settings.MAX_TOKENS
    assert requests[0]["reasoning_effort"] == "low"


async def test_call_other_model_sends_temperature_without_reasoning(monkeypatch):
    use_model(monkeypatch, "SYNTHESIS", "openai", "gpt-4o-mini")
    client = LLMClient()
    requests = replying(client, completion("report"))

    await client.call_synthesis("system", "sources")

    assert requests[0]["temperature"] == settings.TEMPERATURE
    assert requests[0]["max_completion_tokens"] == settings.MAX_TOKENS
    assert "reasoning_effort" not in requests[0]
    assert "max_tokens" not in requests[0]


async def test_call_records_tokens_and_cost(monkeypatch):
    use_model(monkeypatch, "SYNTHESIS", "openai", "priced-model")
    monkeypatch.setattr(settings, "LLM_PRICES", {"priced-model": (1.0, 10.0)})
    client = LLMClient()
    replying(client, completion("report"))

    with capture_logs() as logs:
        await client.call_synthesis("system", "sources")

    [entry] = completed(logs)
    assert entry["role"] == "synthesis"
    assert entry["model"] == "priced-model"
    assert entry["input_tokens"] == 1000
    assert entry["output_tokens"] == 200
    assert entry["cost_usd"] == pytest.approx(0.003)


async def test_call_counts_thinking_tokens_missing_from_completion(monkeypatch):
    """Gemini can report thinking tokens only in the total."""
    use_model(monkeypatch, "EVALUATOR", "gemini", "priced-model")
    monkeypatch.setattr(settings, "LLM_PRICES", {"priced-model": (1.0, 10.0)})
    client = LLMClient()
    replying(client, completion(json.dumps(EVALUATION), usage=(1000, 50, 1350)))

    with capture_logs() as logs:
        await client.call_evaluator("system", "report")

    assert completed(logs)[0]["output_tokens"] == 350


async def test_call_unpriced_model_records_tokens_and_warns(monkeypatch):
    use_model(monkeypatch, "SYNTHESIS", "openai", "unpriced-model")
    client = LLMClient()
    replying(client, completion("report"))

    with capture_logs() as logs:
        await client.call_synthesis("system", "sources")

    assert completed(logs)[0]["cost_usd"] is None
    assert completed(logs)[0]["input_tokens"] == 1000
    assert any(entry["event"] == "llm.price.missing" for entry in logs)


def test_settings_default_models_are_all_priced():
    fields = type(settings).model_fields
    prices = fields["LLM_PRICES"].default

    for role in ("SYNTHESIS", "EVALUATOR", "QUERY_GENERATOR", "CHECKER", "FALLBACK"):
        assert fields[f"{role}_MODEL"].default in prices
    assert fields["EVALUATOR_PROVIDER"].default == "openai"
    assert fields["EVALUATOR_MODEL"].default == "gpt-6.1-terra"
    assert fields["EVALUATOR_MODEL"].default != fields["SYNTHESIS_MODEL"].default
    # The checks are not left to the smallest model (G-114, G-115).
    assert fields["CHECKER_MODEL"].default != fields["QUERY_GENERATOR_MODEL"].default


async def test_call_query_generator_retries_malformed_output():
    client = LLMClient()
    requests = replying(
        client, completion('{"web": []}'), completion(json.dumps(QUERIES))
    )

    with capture_logs() as logs:
        result = await client.call_query_generator("system", "context")

    assert result.model_dump() == QUERIES
    assert len(requests) == 2
    assert len(completed(logs)) == 2


async def test_call_query_generator_accepts_fenced_json():
    client = LLMClient()
    requests = replying(client, completion(f"```json\n{json.dumps(QUERIES)}\n```"))

    result = await client.call_query_generator("system", "context")

    assert result.model_dump() == QUERIES
    assert len(requests) == 1


async def test_call_query_generator_always_malformed_raises_agent_error():
    client = LLMClient()
    requests = replying(client, completion("not json"))

    with pytest.raises(AgentError):
        await client.call_query_generator("system", "context")

    assert len(requests) == settings.LLM_OUTPUT_ATTEMPTS


@pytest.mark.parametrize("content", [None, "", "  \n"])
async def test_call_synthesis_retries_empty_output(content):
    client = LLMClient()
    requests = replying(
        client, completion(content, finish="length"), completion("report")
    )

    assert await client.call_synthesis("system", "sources") == "report"
    assert len(requests) == 2


async def test_call_without_choices_or_usage_raises_agent_error():
    client = LLMClient()
    replying(client, SimpleNamespace(choices=[], usage=None))

    with pytest.raises(AgentError):
        await client.call_synthesis("system", "sources")


async def test_call_evaluator_retries_score_out_of_range():
    client = LLMClient()
    invalid = json.dumps({**EVALUATION, "coverage": 9})
    requests = replying(client, completion(invalid), completion(json.dumps(EVALUATION)))

    result = await client.call_evaluator("system", "report")

    assert result.overall == 4.0
    assert len(requests) == 2


async def test_call_factuality_check_uses_the_checker_model_and_closed_verdicts():
    client = LLMClient()
    requests = replying(
        client,
        completion('{"verdict": "unsure"}'),
        completion('{"verdict": "fabricated", "correction_hint": "Drop it"}'),
    )

    result = await client.call_factuality_check("system", "report")

    assert result.verdict == "fabricated"
    assert requests[-1]["model"] == settings.CHECKER_MODEL
    assert len(requests) == 2


async def test_call_formatter_uses_synthesis_model():
    client = LLMClient()
    requests = replying(client, completion("formatted"))

    assert await client.call_formatter("system", "analysis") == "formatted"
    assert requests[0]["model"] == settings.SYNTHESIS_MODEL


async def test_call_relevance_check_uses_the_checker_model_and_validates():
    client = LLMClient()
    requests = replying(
        client, completion('{"unrelated": "none"}'), completion('{"unrelated": [2]}')
    )

    result = await client.call_relevance_check("system", "sources")

    assert result.unrelated == [2]
    assert requests[-1]["model"] == settings.CHECKER_MODEL
    assert len(requests) == 2


async def test_call_evaluator_runs_the_rubric_with_a_strict_schema():
    """D15: openevals runs the rubric; calls still go through this client."""
    client = LLMClient()
    requests = replying(client, completion(json.dumps(EVALUATION)))

    with capture_logs() as logs:
        result = await client.call_evaluator("rubric", "the report")

    assert result.feedback == "Add actions."
    schema = requests[0]["response_format"]["json_schema"]
    assert schema["strict"] is True
    assert set(schema["schema"]["required"]) == set(EVALUATION)
    assert requests[0]["messages"] == [
        {"role": "system", "content": "rubric"},
        {"role": "user", "content": "the report"},
    ]
    assert completed(logs)[0]["role"] == "evaluator"


async def test_call_evaluator_retries_unreadable_output_then_gives_up():
    client = LLMClient()
    requests = replying(client, completion("not json"))

    with pytest.raises(AgentError):
        await client.call_evaluator("rubric", "report")

    assert len(requests) == settings.LLM_OUTPUT_ATTEMPTS
