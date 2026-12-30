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

    DB_CONNECT_TIMEOUT_SECONDS: float = 10  # allows for a sleeping Neon database
    DB_COMMAND_TIMEOUT_SECONDS: float = 30  # one statement; not migrations

    # ── Redis (cache, sessions, rate limits). Upstash uses rediss://
    REDIS_URL: str = "redis://redis:6379/0"

    # ── LLM APIs (called directly)
    OPENAI_API_KEY: str
    GEMINI_API_KEY: str

    SYNTHESIS_PROVIDER: LLMProvider = "openai"
    SYNTHESIS_MODEL: str = "gpt-5.4-mini"  # merges sources, writes the report
    EVALUATOR_PROVIDER: LLMProvider = "openai"
    EVALUATOR_MODEL: str = "gpt-6.1-terra"  # grades it, with another model
    QUERY_GENERATOR_PROVIDER: LLMProvider = "openai"
    QUERY_GENERATOR_MODEL: str = "gpt-5.4-nano"  # queries and summaries
    # Relevance and factuality checks. The smallest model missed other companies'
    # pages and flagged sound claims (G-114, G-115, replayed 2026-12-21).
    CHECKER_PROVIDER: LLMProvider = "openai"
    CHECKER_MODEL: str = "gpt-5.4-mini"
    FALLBACK_PROVIDER: LLMProvider = "openai"
    FALLBACK_MODEL: str = "gpt-4o-mini"

    # Sent only to reasoning models (GPT-5 and 6, o-series, Gemini 3), which reject or
    # should not be given a temperature. Gemini 3 does not accept "none".
    SYNTHESIS_REASONING_EFFORT: str = "low"
    EVALUATOR_REASONING_EFFORT: str = "low"
    QUERY_GENERATOR_REASONING_EFFORT: str = "none"
    CHECKER_REASONING_EFFORT: str = "low"
    FALLBACK_REASONING_EFFORT: str = "low"

    TEMPERATURE: float = 0.3  # other models only; lower is more consistent
    # Output limits. On reasoning models they include the reasoning tokens.
    MAX_TOKENS: int = 4096  # synthesis output
    MAX_TOKENS_SUMMARY: int = 512  # one source summary
    MAX_TOKENS_QUERIES: int = 1024
    MAX_TOKENS_CHECK: int = 2048  # a relevance or factuality check, reasoning included
    MAX_TOKENS_EVALUATION: int = 2048
    MAX_TOKENS_CHANGES: int = 2048  # the changes an alert scan found

    # USD per 1M (input, output) tokens, standard tier, checked 2026-11-28.
    # Cached-input discounts are ignored. gemini-3.8-flash doubles on 2027-01-01.
    # gpt-6.1-terra costs more above 272K input tokens, far beyond a report.
    LLM_PRICES: dict[str, tuple[float, float]] = {
        "gpt-5.4-mini": (0.75, 4.50),
        "gpt-5.4-nano": (0.20, 1.25),
        "gpt-4o-mini": (0.15, 0.60),
        "gpt-6.1-terra": (1.00, 5.00),
        "text-embedding-3-small": (0.02, 0.0),
        "gemini-3.8-flash": (0.75, 3.75),
        "gemini-3.5-flash-lite": (0.30, 2.50),
    }

    # ── Embeddings (OpenAI)
    EMBEDDING_MODEL: str = "text-embedding-3-small"  # 1536 dimensions
    EMBEDDING_MAX_CHARS: int = 8000  # within the model's input limit

    # ── Search
    SERPER_API_KEY: str

    # ── Page extraction
    FIRECRAWL_API_KEY: str = ""  # without it there is no backup
    FIRECRAWL_CREDIT_LIMIT: int = 9000  # of 10,000 one-time credits
    FIRECRAWL_TIMEOUT: int = 60
    CRAWLER_USER_AGENT: str = "ResearchBot/1.0"  # also matched against robots.txt
    PAGE_TIMEOUT_SECONDS: float = 20  # one page, including its redirects
    PAGE_CONCURRENCY: int = 8
    MAX_PAGE_BYTES: int = 3_000_000

    # ── Community sources (Hacker News, Bluesky; no keys)
    COMMUNITY_RESULTS: int = 3  # posts kept from each
    COMMUNITY_TIMEOUT: int = 15

    # ── Email
    # Sent over SMTP (MAIL_* in src/auth/config.py). Resend is switched off.
    # RESEND_API_KEY: str
    # RESEND_FROM_EMAIL: str

    # ── Retries: attempts include the first call; waits are seconds
    LLM_RETRY_COUNT: int = 3
    LLM_RETRY_MIN_WAIT: int = 1
    LLM_RETRY_MAX_WAIT: int = 16
    LLM_OUTPUT_ATTEMPTS: int = Field(default=2, ge=1)  # empty or malformed output
    SERPER_RETRY_COUNT: int = 2
    SERPER_RETRY_MIN_WAIT: int = 1
    SERPER_RETRY_MAX_WAIT: int = 8

    # ── Timeouts (seconds)
    LLM_TIMEOUT: int = 60
    SERPER_TIMEOUT: int = 30
    DISCOVERY_TIMEOUT_SECONDS: float = 120  # page discovery job, overall
    DISCOVERY_STALE_MINUTES: int = Field(
        default=15, ge=1
    )  # a search this old is taken to be lost, so it may be asked again
    DISCOVERY_REQUESTS_PER_MINUTE: int = Field(default=5, ge=1)  # per address

    # ── Reports
    RESEND_REQUESTS_PER_HOUR: int = Field(default=5, ge=1)  # per user

    # ── Research agent
    MAX_RESEARCH_LOOPS: int = 3
    MAX_EVAL_RETRIES: int = 2
    MIN_SOURCE_COUNT: int = 5  # below this, warn in the report
    TARGET_SOURCE_COUNT: int = 15
    SAVED_PAGE_LIMIT: int = 5  # the competitor's own pages among them
    RELEVANCE_REFERENCE_CHARS: int = 600  # of its own page shown to the relevance check
    PRODUCT_PAGE_LIMIT: int = 3  # pages of the user's product site read per run
    PRODUCT_PAGE_CHARS: int = 1500  # of each, passed on as its summary
    PRODUCT_PAGES_TTL: int = 86_400  # how long the chosen pages are remembered
    QUALITY_SCORE_THRESHOLD: float = 4.0
    MIN_REPORT_WORDS: int = 500
    SOURCE_DEDUP_THRESHOLD: float = 0.92
    CREDIBILITY_SCORE_THRESHOLD: float = 0.5

    # ── Evaluation: reports to review, and the bars of an evaluation run
    REVIEW_MAX_RATING: int = 2  # stars; reports rated this low are listed
    EVAL_FAITHFULNESS_THRESHOLD: float = 0.90  # average over the golden set
    EVAL_RELEVANCE_THRESHOLD: float = 0.85
    MAX_TOKENS_JUDGE: int = 4096  # one judgement, reasoning included

    # ── Retention and data rights
    REPORT_RETENTION_MONTHS: int = Field(default=12, ge=1)  # the newest is kept
    ALERT_RETENTION_MONTHS: int = Field(default=12, ge=1)
    JOB_RETENTION_DAYS: int = Field(default=90, ge=1)  # finished jobs
    ACCOUNT_DELETION_GRACE_DAYS: int = Field(default=30, ge=1)

    # ── Caching TTLs (seconds)
    NEWS_CACHE_TTL: int = 86_400
    WEBSITE_CACHE_TTL: int = 604_800
    SEMANTIC_CACHE_TTL: int = 86_400
    SEMANTIC_CACHE_THRESHOLD: float = 0.90  # how alike two queries must be

    # ── Background jobs: Celery in development, QStash in production
    JOB_QUEUE: Literal["celery", "qstash"] | None = None  # follows ENVIRONMENT
    CELERY_BROKER_URL: str = ""  # empty means REDIS_URL
    QSTASH_URL: str = "https://qstash.upstash.io"
    QSTASH_TOKEN: str = ""
    QSTASH_CURRENT_SIGNING_KEY: str = ""
    QSTASH_NEXT_SIGNING_KEY: str = ""
    JOBS_BASE_URL: str = ""  # this app's public address, which QStash calls
    JOB_STEP_ATTEMPTS: int = Field(default=3, ge=1, le=3)  # free QStash: 3 retries
    JOB_RETRY_DELAY_SECONDS: int = 60
    JOB_STEP_TIMEOUT_SECONDS: float = 270  # within the host's 300-second limit
    JOB_LEASE_SECONDS: float = 300  # how long one delivery owns its step

    EMAIL_TIMEOUT_SECONDS: float = 30  # well within a delivery's lease
    DELIVERY_SWEEP_INTERVAL_SECONDS: int = 900  # how often unsent emails are sought
    DELIVERY_SWEEP_AFTER_SECONDS: int = 900  # longer than the normal retries take

    # ── Rate limits
    # Per plan (spec 011): products and competitors kept, and research runs a user starts a day.
    FREE_PRODUCTS: int = Field(default=1, ge=0)
    PAID_PRODUCTS: int = Field(default=5, ge=0)
    FREE_COMPETITORS: int = Field(default=3, ge=0)
    PAID_COMPETITORS: int = Field(default=15, ge=0)
    FREE_RUNS_PER_DAY: int = Field(default=5, ge=0)
    PAID_RUNS_PER_DAY: int = Field(default=30, ge=0)
    AUTH_RATE_LIMIT_PER_MINUTE: int = 20  # per client address and route group

    # ── Scheduling
    SCHEDULE_GROUP_SIZE: int = Field(default=10, ge=1)
    SCHEDULE_GROUP_INTERVAL_MINUTES: int = Field(default=5, ge=1)
    ALERT_SCAN_INTERVAL_HOURS: int = Field(default=24, ge=1)
    MAX_ALERTS_PER_SCAN: int = Field(default=5, ge=1)

    # ── Cost monitoring
    MONTHLY_BUDGET_USD: float = 500.0
    COST_ALERT_THRESHOLD: float = 400.0  # model cost in one calendar month (UTC)
    ADMIN_ALERT_EMAIL: str = ""  # gets the cost alert; empty means it is only logged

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
    def _choose_job_queue(self) -> Self:
        production = self.ENVIRONMENT == "production"
        if self.JOB_QUEUE is None:
            self.JOB_QUEUE = "qstash" if production else "celery"
        if self.JOB_QUEUE == "celery":
            if production:
                raise ValueError("Production runs jobs with QStash, not Celery.")
            self.CELERY_BROKER_URL = self.CELERY_BROKER_URL or self.REDIS_URL
            return self
        needed = (
            "QSTASH_TOKEN",
            "QSTASH_CURRENT_SIGNING_KEY",
            "QSTASH_NEXT_SIGNING_KEY",
            "JOBS_BASE_URL",
        )
        if missing := [name for name in needed if not getattr(self, name)]:
            raise ValueError(f"QStash also needs: {', '.join(missing)}")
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
