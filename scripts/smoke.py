"""
Smoke test: call a running app over HTTP, one OK/FAIL line per behaviour.

    BASE_URL=http://localhost:8000 SMOKE_TOKEN=<access token> python scripts/smoke.py

Adding the competitor queues a job that visits its public website to discover
pages, so the Celery worker must be running. By default nothing here spends API
credits or sends email.

SMOKE_RESEARCH=1 also requests research and waits for it. That runs the real
pipeline, which SPENDS API CREDITS and uses one of the user's daily runs.
"""

import os
import sys
import time
import uuid

import httpx

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")
TOKEN = os.environ.get("SMOKE_TOKEN")
SITE = os.environ.get("SMOKE_SITE", "https://example.com")
COMPETITORS = "/api/v1/competitors"
RESEARCH = "/api/v1/research"
UNWANTED = {"careers", "jobs", "contact", "login", "legal", "privacy", "terms"}
RUN_RESEARCH = os.environ.get("SMOKE_RESEARCH") == "1"

failures = 0


def check(
    label: str, response: httpx.Response, status: int, passes: bool = True
) -> None:
    global failures
    ok = response.status_code == status and passes
    failures += not ok
    detail = "" if ok else f"  got {response.status_code}: {response.text[:200]}"
    print(f"{'OK  ' if ok else 'FAIL'}  {status}  {label}{detail}")


def wait_for(
    client: httpx.Client, url: str, field: str, unfinished: set[str], seconds: int
) -> httpx.Response:
    """Read `url` until its `field` leaves the unfinished values, or time is up."""
    deadline = time.monotonic() + seconds
    while True:
        response = client.get(url)
        done = response.json().get("data", {}).get(field) not in unfinished
        if done or time.monotonic() >= deadline:
            return response
        time.sleep(2)


def research(client: httpx.Client, competitor_id: str) -> None:
    triggered = client.post(
        f"{RESEARCH}/trigger", json={"competitor_id": competitor_id}
    )
    check("request research", triggered, 202)
    if triggered.status_code != 202:
        return
    job_url = f"{RESEARCH}/jobs/{triggered.json()['data']['job_id']}"
    job = wait_for(client, job_url, "status", {"pending", "running"}, 900)
    check("research completed", job, 200, job.json()["data"]["status"] == "completed")


def main() -> int:
    if not TOKEN:
        print("FAIL  SMOKE_TOKEN is not set (see scripts/smoke_token.py)")
        return 1

    name = f"Smoke {uuid.uuid4().hex[:8]}"
    body = {"name": name, "main_url": SITE}
    auth = {"Authorization": f"Bearer {TOKEN}"}

    with httpx.Client(base_url=BASE_URL, timeout=60) as anonymous:
        check("health", anonymous.get("/health"), 200)
        check("admin page removed", anonymous.get("/admin/"), 404)
        check("competitors need a token", anonymous.get(COMPETITORS), 401)
        check(
            "unsigned job call refused",
            anonymous.post(
                "/api/v1/jobs/research-step",
                json={"job_id": str(uuid.uuid4()), "sequence": 0},
            ),
            401,
        )

    with httpx.Client(base_url=BASE_URL, timeout=60, headers=auth) as client:
        check("read profile", client.get("/api/v1/profile"), 200)
        check(
            "profile name cannot be null",
            client.patch("/api/v1/profile", json={"first_name": None}),
            422,
        )

        created = client.post(COMPETITORS, json=body)
        check("add competitor", created, 201)
        if created.status_code != 201:
            return 1
        url = f"{COMPETITORS}/{created.json()['data']['id']}"
        found = wait_for(
            client, url, "discovery_status", {"pending", "discovering"}, 180
        )
        data = found.json()["data"]
        sources = data["sources"]
        check(
            f"pages discovered by the worker ({len(sources)})",
            found,
            200,
            data["discovery_status"] == "ready" and bool(sources),
        )
        for source in sources:
            print(f"        page: {source['url']}")
        unwanted = [
            source["url"]
            for source in sources
            if UNWANTED.intersection(httpx.URL(source["url"]).path.split("/"))
        ]
        check("no careers, contact, login or legal pages", found, 200, not unwanted)
        read = client.get(url)
        check("read competitor", read, 200, bool(read.json()["data"]["sources"]))
        listed = client.get(COMPETITORS, params={"limit": 100})
        check("list competitors", listed, 200, name in listed.text)
        check("duplicate name refused", client.post(COMPETITORS, json=body), 409)
        check(
            "private address refused",
            client.post(
                COMPETITORS, json={"name": "x", "main_url": "http://169.254.169.254"}
            ),
            422,
        )
        check("name cannot be null", client.patch(url, json={"name": None}), 422)
        renamed = client.patch(url, json={"name": f"{name} B"})
        check(
            "rename competitor", renamed, 200, bool(renamed.json()["data"]["sources"])
        )
        if RUN_RESEARCH:
            research(client, url.rsplit("/", 1)[1])
        check("list jobs", client.get(f"{RESEARCH}/jobs"), 200)
        check(
            "research for an unknown competitor refused",
            client.post(
                f"{RESEARCH}/trigger", json={"competitor_id": str(uuid.uuid4())}
            ),
            404,
        )
        check("delete competitor", client.delete(url), 204)
        check("deleted competitor is gone", client.get(url), 404)

    print(f"\n{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
