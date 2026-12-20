"""AC-JOB-3: only a correctly signed call from the queue runs a job step."""

import base64
import hashlib
import json
import time
import uuid

import jwt
import pytest
from httpx import AsyncClient

from src.config import settings

RESEARCH = "/api/v1/jobs/research-step"
DISCOVERY = "/api/v1/jobs/discovery"


class RecordingDispatcher:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.error: Exception | None = None

    async def run(self, task: str, message) -> None:
        self.calls.append((task, message.model_dump(mode="json")))
        if self.error:
            raise self.error


@pytest.fixture
def dispatcher(app) -> RecordingDispatcher:
    from src.jobs.dependencies import get_job_dispatcher

    recorder = RecordingDispatcher()
    app.dependency_overrides[get_job_dispatcher] = lambda: recorder
    return recorder


def sign(
    body: bytes,
    path: str = RESEARCH,
    key: str | None = None,
    expires_in: int = 300,
    issuer: str = "Upstash",
) -> str:
    """A signature built the way QStash builds it."""
    now = int(time.time())
    digest = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).decode()
    return jwt.encode(
        {
            "iss": issuer,
            "sub": f"{settings.JOBS_BASE_URL}{path}",
            "exp": now + expires_in,
            "nbf": now - 600,
            "body": digest,
        },
        key or settings.QSTASH_CURRENT_SIGNING_KEY,
        algorithm="HS256",
    )


def step_body() -> bytes:
    return json.dumps({"job_id": str(uuid.uuid4()), "sequence": 0}).encode()


async def post(client: AsyncClient, body: bytes, signature: str | None, path=RESEARCH):
    headers = {"Content-Type": "application/json"}
    if signature is not None:
        headers["Upstash-Signature"] = signature
    return await client.post(path, content=body, headers=headers)


@pytest.mark.parametrize(
    "key", ["QSTASH_CURRENT_SIGNING_KEY", "QSTASH_NEXT_SIGNING_KEY"]
)
async def test_job_endpoint_signed_call_runs_the_step(client, dispatcher, key):
    body = step_body()

    response = await post(client, body, sign(body, key=getattr(settings, key)))

    assert response.status_code == 200
    assert response.json()["status"] == "success"
    assert dispatcher.calls == [("research-step", json.loads(body))]


async def test_discovery_endpoint_signed_call_runs_discovery(client, dispatcher):
    body = json.dumps({"competitor_id": str(uuid.uuid4()), "run": 2}).encode()

    response = await post(client, body, sign(body, DISCOVERY), DISCOVERY)

    assert response.status_code == 200
    assert dispatcher.calls == [("discovery", json.loads(body))]


@pytest.mark.parametrize(
    "make_signature",
    [
        lambda body: None,
        lambda body: "not-a-token",
        lambda body: sign(body, key="someone-elses-key-of-at-least-32-bytes"),
        lambda body: sign(body, DISCOVERY),
        lambda body: sign(b'{"other": "body"}'),
        lambda body: sign(body, expires_in=-60),
        lambda body: sign(body, issuer="Someone"),
    ],
    ids=["missing", "garbage", "key", "address", "body", "expired", "issuer"],
)
async def test_job_endpoint_bad_signature_returns_401_and_runs_nothing(
    client, dispatcher, make_signature
):
    body = step_body()

    response = await post(client, body, make_signature(body))

    assert response.status_code == 401
    assert response.json()["err_code"] == "invalid_signature"
    assert dispatcher.calls == []


async def test_job_endpoint_without_signing_keys_refuses_every_call(
    client, dispatcher, monkeypatch
):
    body = step_body()
    signature = sign(body)
    monkeypatch.setattr(settings, "QSTASH_CURRENT_SIGNING_KEY", "")
    monkeypatch.setattr(settings, "QSTASH_NEXT_SIGNING_KEY", "")

    response = await post(client, body, signature)

    assert response.status_code == 401
    assert dispatcher.calls == []


@pytest.mark.parametrize(
    "error_name, status",
    [("JobStepFailed", 500), ("JobStepBusy", 503)],
)
async def test_job_endpoint_unfinished_step_asks_for_redelivery(
    client, dispatcher, error_name, status
):
    from src.jobs import exceptions

    dispatcher.error = getattr(exceptions, error_name)()
    body = step_body()

    response = await post(client, body, sign(body))

    assert response.status_code == status
    assert response.json()["status"] == "failure"


async def test_job_endpoint_busy_step_says_when_to_come_back(client, dispatcher):
    from src.jobs.exceptions import JobStepBusy

    dispatcher.error = JobStepBusy(retry_after=120)
    body = step_body()

    response = await post(client, body, sign(body))

    assert response.headers["retry-after"] == "120"
