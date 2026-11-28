"""
LLM client: OpenAI and Gemini through one interface.

Both speak the OpenAI chat completions protocol; Gemini has its own base URL.
Each role's provider and model come from settings. No LangChain here.

  - call_synthesis()        → SYNTHESIS_*        merges sources, writes the report
  - call_evaluator()        → EVALUATOR_*        grades it, with another provider
  - call_query_generator()  → QUERY_GENERATOR_*  generates search queries
  - call_summariser()       → QUERY_GENERATOR_*  summarises one source

Retries happen here only (the SDK's own are off) and only for failures that can
pass: connection errors, timeouts, rate limits and server errors. After those
are exhausted the fallback model is tried. Structured output is requested in the
prompt and validated with Pydantic.
"""

from openai import APIConnectionError, APIError, APIStatusError, AsyncOpenAI
from pydantic import BaseModel, ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import AgentError

log = get_logger(__name__)

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class QueryGeneratorOutput(BaseModel):
    web: list[str]  # 2 queries: general web search
    news: list[str]  # 1 query: news and press
    social: list[str]  # 2 queries: reviews, Reddit, Hacker News, Bluesky


def is_retryable(exc: BaseException) -> bool:
    """A bad request fails the same way again; these may not."""
    if isinstance(exc, APIConnectionError):  # includes timeouts
        return True
    return isinstance(exc, APIStatusError) and exc.status_code in RETRYABLE_STATUS_CODES


class LLMClient:
    def __init__(self) -> None:
        options = {"timeout": settings.LLM_TIMEOUT, "max_retries": 0}
        self.clients = {
            "openai": AsyncOpenAI(api_key=settings.OPENAI_API_KEY, **options),
            "gemini": AsyncOpenAI(
                api_key=settings.GEMINI_API_KEY, base_url=GEMINI_BASE_URL, **options
            ),
        }

    def client_for(self, role: str) -> AsyncOpenAI:
        """`role` is a settings prefix such as "evaluator"."""
        return self.clients[getattr(settings, f"{role.upper()}_PROVIDER")]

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
    async def _call(
        self,
        role: str,
        system_prompt: str,
        user_message: str,
        max_tokens: int,
        temperature: float | None = None,
    ) -> str:
        """One model call, retried on transient errors."""
        response = await self.client_for(role).chat.completions.create(
            model=getattr(settings, f"{role.upper()}_MODEL"),
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            max_tokens=max_tokens,
            temperature=settings.TEMPERATURE if temperature is None else temperature,
        )
        return response.choices[0].message.content or ""

    async def _call_with_fallback(
        self,
        role: str,
        system_prompt: str,
        user_message: str,
        max_tokens: int,
        temperature: float | None = None,
    ) -> str:
        """Primary model, then the fallback if the failure was transient."""
        arguments = (system_prompt, user_message, max_tokens, temperature)
        try:
            return await self._call(role, *arguments)
        except APIError as exc:
            log.error("llm.primary_model.failed", role=role, error=str(exc))
            if not is_retryable(exc):
                raise AgentError() from exc
        try:
            return await self._call("fallback", *arguments)
        except APIError as exc:
            log.error("llm.fallback_model.failed", role=role, error=str(exc))
            raise AgentError() from exc

    # Public methods — plain string output

    async def call_synthesis(self, system_prompt: str, sources: str) -> str:
        """
        Merges validated sources into the full report.
        Flagship model — best at handling noisy mixed data across 15+ sources.
        """
        return await self._call_with_fallback(
            role="synthesis",
            system_prompt=system_prompt,
            user_message=sources,
            max_tokens=settings.MAX_TOKENS,
        )

    async def call_evaluator(self, system_prompt: str, report: str) -> str:
        """
        Grades report quality. Gemini deliberately — different provider
        from synthesis to avoid the bias of an LLM grading its own work.
        Output is short: a score + brief feedback, not a full report.
        """
        return await self._call_with_fallback(
            role="evaluator",
            system_prompt=system_prompt,
            user_message=report,
            max_tokens=512,
        )

    async def call_summariser(self, system_prompt: str, source_content: str) -> str:
        """
        Summarises one source before synthesis. Runs up to 15x per report
        so cost matters — uses the same cheap model as router/query generator.
        """
        return await self._call_with_fallback(
            role="query_generator",
            system_prompt=system_prompt,
            user_message=source_content,
            max_tokens=settings.MAX_TOKENS_SUMMARY,
        )

    # Public methods — structured output (Pydantic)

    async def call_query_generator(
        self, system_prompt: str, competitor_context: str
    ) -> QueryGeneratorOutput:
        """
        Generates 3-5 targeted search queries split by channel.

        The system prompt in query_generator_v1.yaml must instruct the model
        to respond ONLY with JSON matching:
        {"web": [...], "news": [...], "social": [...]}
        """
        raw = await self._call_with_fallback(
            role="query_generator",
            system_prompt=system_prompt,
            user_message=competitor_context,
            max_tokens=256,
        )
        try:
            return QueryGeneratorOutput.model_validate_json(raw)
        except ValidationError as exc:
            log.warning("llm.query_generator.parse_failed", error=str(exc))
            raise AgentError("Query generator returned unparseable output") from exc

    async def close(self) -> None:
        for client in self.clients.values():
            await client.close()
