"""
Every application error subclasses ARCIPError. `message` is shown to the
client and `error_code` identifies the case. Handlers are registered in each
domain's errors.py and mapped to a status there.
"""


class ARCIPError(Exception):
    message: str = "An error occurred"
    error_code: str = "internal_error"

    def __init__(self, message: str | None = None) -> None:
        if message:
            self.message = message
        super().__init__(self.message)


class UnprocessableEntity(ARCIPError):
    """The request is well formed but cannot be processed."""

    message = "The request could not be processed due to validation errors"
    error_code = "unprocessable_entity"


class InsufficientPermission(ARCIPError):
    """An admin-only action was attempted by someone else."""

    message = "You do not have sufficient permissions to perform this action"
    error_code = "insufficient_permission"


class NotFound(ARCIPError):
    """Missing, or owned by another user: the two are never distinguished."""

    message = "Resource not found"
    error_code = "not_found"


class RateLimitExceeded(ARCIPError):
    message = "Too many requests. Please slow down."
    error_code = "rate_limit_exceeded"


class ServiceError(ARCIPError):
    """An external service (search, extraction, email, cache) failed."""

    message = "A backend service is unavailable"
    error_code = "service_error"


class AgentError(ARCIPError):
    """Both the primary and fallback models failed, or returned unusable output."""

    message = "Research agent is currently unavailable"
    error_code = "agent_error"


class ResearchJobError(ARCIPError):
    """A research job failed after all retries."""

    message = "The research job failed. Please try again."
    error_code = "research_job_error"


class GuardrailError(ARCIPError):
    """Input or output safety check failure, normally handled inside the pipeline."""

    message = "Content failed safety check"
    error_code = "guardrail_error"


class PromptInjectionError(GuardrailError):
    """Fetched content contains instruction-like text."""

    message = "Potential prompt injection detected in scraped content"


class OutputGuardrailError(GuardrailError):
    """A generated report failed an output check."""

    message = "Generated report did not pass quality checks"
