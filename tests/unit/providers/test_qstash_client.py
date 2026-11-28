"""Publishing to QStash, against a fake transport."""

import json

import httpx
import pytest

from src.config import settings
from src.exceptions import ServiceError
from src.providers.qstash_client import QStashQueue


def queue(handler) -> QStashQueue:
    return QStashQueue(transport=httpx.MockTransport(handler))


async def test_publish_sends_the_message_to_the_job_endpoint():
    sent: list[httpx.Request] = []

    def handler(request):
        sent.append(request)
        return httpx.Response(201, json={"messageId": "msg_1"})

    await queue(handler).publish("research-step", {"sequence": 1}, "research-a-1")

    [request] = sent
    assert request.method == "POST"
    assert str(request.url) == (
        "https://qstash.test/v2/publish/http://testserver/api/v1/jobs/research-step"
    )
    assert request.headers["Authorization"] == "Bearer test-qstash-token"
    assert request.headers["Upstash-Deduplication-Id"] == "research-a-1"
    assert request.headers["Upstash-Retries"] == str(settings.JOB_STEP_ATTEMPTS)
    assert request.headers["Upstash-Retry-Delay"] == str(
        settings.JOB_RETRY_DELAY_SECONDS * 1000
    )
    assert json.loads(request.content) == {"sequence": 1}


async def test_publish_retries_a_temporary_failure():
    answers = [httpx.Response(503), httpx.Response(201, json={"messageId": "m"})]

    await queue(lambda request: answers.pop(0)).publish("discovery", {}, "d-1")

    assert answers == []


@pytest.mark.parametrize("status, calls", [(401, 1), (429, 3), (500, 3)])
async def test_publish_failure_raises_service_error(status, calls):
    made: list[int] = []

    def handler(request):
        made.append(1)
        return httpx.Response(status)

    with pytest.raises(ServiceError):
        await queue(handler).publish("discovery", {}, "d-1")

    assert len(made) == calls


async def test_publish_unreachable_raises_service_error():
    def handler(request):
        raise httpx.ConnectError("down")

    with pytest.raises(ServiceError):
        await queue(handler).publish("discovery", {}, "d-1")
