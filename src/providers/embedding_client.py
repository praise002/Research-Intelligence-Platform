"""
OpenAI embeddings (D16), used to spot near-identical sources and similar
queries. Each call is logged with its tokens and cost, like any model call.
"""

from openai import APIError, AsyncOpenAI
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.providers.llm_client import TokenUsage, estimate_cost, is_retryable
from src.providers.usage import record_usage

log = get_logger(__name__)


class EmbeddingClient:
    def __init__(self) -> None:
        self.client = AsyncOpenAI(
            api_key=settings.OPENAI_API_KEY,
            timeout=settings.LLM_TIMEOUT,
            max_retries=0,
        )

    @retry(
        stop=stop_after_attempt(settings.LLM_RETRY_COUNT),
        wait=wait_exponential(
            multiplier=1,
            min=settings.LLM_RETRY_MIN_WAIT,
            max=settings.LLM_RETRY_MAX_WAIT,
        ),
        retry=retry_if_exception(is_retryable),
        reraise=True,
    )
    async def _create(self, texts: list[str]):
        return await self.client.embeddings.create(
            model=settings.EMBEDDING_MODEL, input=texts
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """One vector per text, in order. Long texts are cut to the model's limit."""
        try:
            response = await self._create(
                [text[: settings.EMBEDDING_MAX_CHARS] for text in texts]
            )
        except APIError as exc:
            log.error("llm.embedding.failed", error=str(exc))
            raise ServiceError("Embeddings are unavailable") from exc

        usage = TokenUsage(response.usage.prompt_tokens, 0)
        cost = estimate_cost(settings.EMBEDDING_MODEL, usage)
        record_usage(
            "embedding",
            input_tokens=usage.input_tokens,
            output_tokens=0,
            cost_usd=cost,
        )
        log.info(
            "llm.call.completed",
            role="embedding",
            provider="openai",
            model=settings.EMBEDDING_MODEL,
            input_tokens=usage.input_tokens,
            output_tokens=0,
            cost_usd=cost,
        )
        return [item.embedding for item in sorted(response.data, key=lambda d: d.index)]

    async def close(self) -> None:
        await self.client.close()
