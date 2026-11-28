from typing import Annotated, Any, Literal

from pydantic import (
    AnyUrl,
    BeforeValidator,
    Field,
    HttpUrl,
    computed_field,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing_extensions import Self

LLMProvider = Literal["openai", "gemini"]


def parse_csv(v: Any) -> list[str] | str:
    """
    Accepts a comma-separated string or a list, because hosting platforms
    provide environment variables as strings.

    Example: BACKEND_CORS_ORIGINS=http://localhost:3000,https://app.arcip.com
    """
    if isinstance(v, str) and not v.startswith("["):
        return [i.strip() for i in v.split(",") if i.strip()]
    elif isinstance(v, list | str):
        return v
    raise ValueError(v)


def empty_to_none(v: Any) -> Any:
    """Converts empty strings to None, so '' is not treated as a URL."""
    if v == "" or v is None:
        return None
    return v


class Settings(BaseSettings):
    """Global configuration, loaded from the environment and `.env`."""

    # ── Application
    PROJECT_NAME: str = "Reve Research AI"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: Literal["local", "test", "production"] = "local"
    SECRET_KEY: str = Field(min_length=1)  # signs the OAuth session cookie

    FRONTEND_CALLBACK_URL: str
    FRONTEND_HOST: str = "http://localhost:5173"

    # ── Hosts and CORS
    ALLOWED_HOSTS: Annotated[list[str] | str, BeforeValidator(parse_csv)] = [
        "localhost",
        "127.0.0.1",
        "*.ngrok-free.app",
    ]
    # Set by Vercel for each deployment.
    VERCEL_URL: str | None = None
    VERCEL_BRANCH_URL: str | None = None
    VERCEL_PROJECT_PRODUCTION_URL: str | None = None
    BACKEND_CORS_ORIGINS: Annotated[list[AnyUrl] | str, BeforeValidator(parse_csv)] = []

    # ── Database
    # Either DATABASE_URL or all POSTGRES_* variables.
    DATABASE_URL: str | None = None
    POSTGRES_USER: str | None = None
    POSTGRES_PASSWORD: str | None = None
    POSTGRES_HOST: str | None = None
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str | None = None

    # ── Redis (cache, sessions, rate limits). Upstash uses rediss://
    REDIS_URL: str = "redis://redis:6379/0"

    # ── LLM APIs (called directly)
    OPENAI_API_KEY: str
    GEMINI_API_KEY: str

    SYNTHESIS_PROVIDER: LLMProvider = "openai"
    SYNTHESIS_MODEL: str = "gpt-5.4-mini"  # merges sources, writes the report
    EVALUATOR_PROVIDER: LLMProvider = "gemini"
    EVALUATOR_MODEL: str = "gemini-2.5-flash"  # grades it, with another provider
    QUERY_GENERATOR_PROVIDER: LLMProvider = "openai"
    QUERY_GENERATOR_MODEL: str = "gpt-5.4-nano"  # queries and summaries
    FALLBACK_PROVIDER: LLMProvider = "openai"
    FALLBACK_MODEL: str = "gpt-4o-mini"

    TEMPERATURE: float = 0.3  # lower is more consistent
    MAX_TOKENS: int = 4096  # synthesis output
    MAX_TOKENS_SUMMARY: int = 512  # one source summary

    # ── Search
    SERPER_API_KEY: str

    # ── Email
    RESEND_API_KEY: str
    RESEND_FROM_EMAIL: str

    # ── Retries: attempts include the first call; waits are seconds
    LLM_RETRY_COUNT: int = 3
    LLM_RETRY_MIN_WAIT: int = 1
    LLM_RETRY_MAX_WAIT: int = 16
    SERPER_RETRY_COUNT: int = 2
    SERPER_RETRY_MIN_WAIT: int = 1
    SERPER_RETRY_MAX_WAIT: int = 8

    # ── Timeouts (seconds)
    LLM_TIMEOUT: int = 60
    SERPER_TIMEOUT: int = 30
    DISCOVERY_TIMEOUT_SECONDS: float = 20  # competitor page discovery, overall

    # ── Research agent
    MAX_RESEARCH_LOOPS: int = 3
    MAX_EVAL_RETRIES: int = 2
    MIN_SOURCE_COUNT: int = 5  # below this, warn in the report
    TARGET_SOURCE_COUNT: int = 15
    QUALITY_SCORE_THRESHOLD: float = 4.0
    MIN_REPORT_WORDS: int = 500
    SOURCE_DEDUP_THRESHOLD: float = 0.92
    CREDIBILITY_SCORE_THRESHOLD: float = 0.5

    # ── Caching TTLs (seconds)
    NEWS_CACHE_TTL: int = 86_400
    WEBSITE_CACHE_TTL: int = 604_800
    SEMANTIC_CACHE_TTL: int = 86_400

    # ── Rate limits
    ON_DEMAND_JOBS_PER_DAY: int = 10
    AUTH_RATE_LIMIT_PER_MINUTE: int = 20  # per client address and route group

    # ── Scheduling
    SCHEDULE_GROUP_SIZE: int = 10
    SCHEDULE_GROUP_INTERVAL_MINUTES: int = 5

    # ── Cost monitoring
    MONTHLY_BUDGET_USD: float = 500.0
    COST_ALERT_THRESHOLD: float = 400.0

    # ── Observability
    LOG_LEVEL: str = "INFO"
    LANGCHAIN_TRACING_V2: bool = False
    LANGCHAIN_API_KEY: str = ""
    LANGCHAIN_PROJECT: str = "Reve Research AI"
    SENTRY_DSN: Annotated[HttpUrl | None, BeforeValidator(empty_to_none)] = None

    @computed_field
    @property
    def all_cors_origins(self) -> list[str]:
        """CORS origins without trailing slashes."""
        return [str(origin).rstrip("/") for origin in self.BACKEND_CORS_ORIGINS]

    @computed_field
    @property
    def all_allowed_hosts(self) -> list[str]:
        platform = (
            self.VERCEL_URL,
            self.VERCEL_BRANCH_URL,
            self.VERCEL_PROJECT_PRODUCTION_URL,
        )
        return [*self.ALLOWED_HOSTS, *(host for host in platform if host)]

    @model_validator(mode="after")
    def _enforce_non_default_secrets(self) -> Self:
        if self.SECRET_KEY == "changethis" and self.ENVIRONMENT != "local":
            raise ValueError('SECRET_KEY is "changethis". Set a real value.')
        return self

    @model_validator(mode="after")
    def _assemble_db_url(self) -> Self:
        if self.DATABASE_URL:
            return self
        if not all(
            (
                self.POSTGRES_USER,
                self.POSTGRES_PASSWORD,
                self.POSTGRES_HOST,
                self.POSTGRES_DB,
            )
        ):
            raise ValueError("Provide either DATABASE_URL or all POSTGRES_* variables.")
        self.DATABASE_URL = (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )
        return self

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()  # type: ignore
