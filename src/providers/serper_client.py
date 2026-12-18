"""
Serper: Google search results as URL, title and snippet. Page content is
fetched separately.
"""

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.providers.usage import record_search

log = get_logger(__name__)

SERPER_BASE_URL = "https://google.serper.dev"
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

DATE_RANGE_MAP = {
    "hour": "qdr:h",
    "day": "qdr:d",
    "week": "qdr:w",
    "month": "qdr:m",
    "year": "qdr:y",
}


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in RETRYABLE_STATUS_CODES
    return isinstance(exc, httpx.TransportError)


class SerperClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.client = httpx.AsyncClient(
            base_url=SERPER_BASE_URL,
            timeout=settings.SERPER_TIMEOUT,
            headers={"X-API-KEY": settings.SERPER_API_KEY},
            transport=transport,
        )

    @retry(
        stop=stop_after_attempt(settings.SERPER_RETRY_COUNT),
        wait=wait_exponential(
            multiplier=1,
            min=settings.SERPER_RETRY_MIN_WAIT,
            max=settings.SERPER_RETRY_MAX_WAIT,
        ),
        retry=retry_if_exception(_is_retryable),
        reraise=True,
    )
    async def _post(self, path: str, payload: dict) -> dict:
        response = await self.client.post(path, json=payload)
        response.raise_for_status()
        record_search()
        return response.json()

    async def search(
        self,
        query: str,
        max_results: int = 5,
        date_range: str | None = "month",
        scope: str | None = None,  # used by the cache in front of this client
    ) -> list[dict]:
        """
        Return {url, title, snippet} dicts. `date_range` is one of
        DATE_RANGE_MAP's keys, or None for any date.
        """
        payload = {"q": query}
        if date_range is not None:
            if date_range not in DATE_RANGE_MAP:
                raise ValueError(
                    f"Invalid date_range: {date_range!r}. "
                    f"Must be one of {list(DATE_RANGE_MAP)}"
                )
            payload["tbs"] = DATE_RANGE_MAP[date_range]

        try:
            data = await self._post("/search", payload)
            return [
                {
                    "url": item.get("link", ""),
                    "title": item.get("title", ""),
                    "snippet": item.get("snippet", ""),
                }
                for item in data.get("organic", [])[:max_results]
            ]
        except (
            httpx.HTTPError,
            ValueError,  # not JSON
            TypeError,
            AttributeError,  # not the expected shape
        ) as exc:
            log.error("serper.search.failed", error=str(exc))
            raise ServiceError("Search is unavailable") from exc

    async def close(self) -> None:
        await self.client.aclose()
