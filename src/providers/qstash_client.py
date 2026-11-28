"""
Upstash QStash over HTTP: publishing job messages and checking that a delivery
really came from it.
"""

import base64
import hashlib
import hmac

import httpx
import jwt
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.jobs.enums import JobTask

log = get_logger(__name__)

PUBLISH_ATTEMPTS = 3
TIMEOUT_SECONDS = 10
CLOCK_LEEWAY_SECONDS = 5


def job_url(task: str) -> str:
    """Where QStash delivers a task, and what it signs."""
    base = settings.JOBS_BASE_URL.rstrip("/")
    return f"{base}{settings.API_V1_STR}/jobs/{task}"


def is_valid_signature(signature: str, body: bytes, url: str) -> bool:
    """
    The `Upstash-Signature` token must be signed with the current or next key,
    be unexpired, and name this address and this exact body.
    """
    digest = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).decode()
    for key in (
        settings.QSTASH_CURRENT_SIGNING_KEY,
        settings.QSTASH_NEXT_SIGNING_KEY,
    ):
        if not key:
            continue
        try:
            claims = jwt.decode(
                signature,
                key,
                algorithms=["HS256"],
                issuer="Upstash",
                leeway=CLOCK_LEEWAY_SECONDS,
                options={"require": ["iss", "sub", "exp", "nbf"]},
            )
        except jwt.InvalidTokenError:
            continue
        signed_body = str(claims.get("body", "")).rstrip("=")
        return claims["sub"] == url and hmac.compare_digest(
            signed_body.encode(), digest.rstrip("=").encode()
        )
    return False


def _is_temporary(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or code >= 500
    return isinstance(exc, httpx.TransportError)


class QStashQueue:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.transport = transport

    async def publish(self, task: JobTask, payload: dict, dedup_id: str) -> None:
        try:
            await self._send(task, payload, dedup_id)
        except httpx.HTTPError as exc:
            log.error("qstash.publish.failed", task=str(task), error=str(exc))
            raise ServiceError("The job queue is unavailable") from exc

    # Safe to repeat: QStash drops a message with an ID it has just accepted.
    @retry(
        retry=retry_if_exception(_is_temporary),
        stop=stop_after_attempt(PUBLISH_ATTEMPTS),
        wait=wait_exponential(multiplier=0.5, max=2),
        reraise=True,
    )
    async def _send(self, task: str, payload: dict, dedup_id: str) -> None:
        headers = {
            "Authorization": f"Bearer {settings.QSTASH_TOKEN}",
            "Upstash-Deduplication-Id": dedup_id,
            "Upstash-Retries": str(settings.JOB_STEP_ATTEMPTS),
            "Upstash-Retry-Delay": str(settings.JOB_RETRY_DELAY_SECONDS * 1000),
        }
        base = settings.QSTASH_URL.rstrip("/")
        async with httpx.AsyncClient(
            transport=self.transport, timeout=TIMEOUT_SECONDS
        ) as client:
            response = await client.post(
                f"{base}/v2/publish/{job_url(task)}", json=payload, headers=headers
            )
        response.raise_for_status()
