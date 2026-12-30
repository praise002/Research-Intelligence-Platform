"""
Smoke test: call a running app over HTTP, one OK/FAIL line per behaviour.

    BASE_URL=http://localhost:8000 SMOKE_TOKEN=<access token> python scripts/smoke.py

Adding the competitor queues a job that visits its public website to discover
pages, so the Celery worker must be running. By default nothing here spends API
credits or sends email.

SMOKE_RESEARCH=1 also requests research and waits for it. That runs the real
pipeline, which SPENDS API CREDITS, uses one of the user's daily runs and EMAILS
THE REPORT to that user.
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
REPORTS = "/api/v1/reports"
SCHEDULE = "/api/v1/schedule"
ALERTS = "/api/v1/alerts"
PROFILE = "/api/v1/profile"
PRODUCTS = "/api/v1/products"
ADMIN_LOGS = "/api/v1/admin/logs"
ADMIN_REVIEW = "/api/v1/admin/reports/review"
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
    listed = client.get(REPORTS)
    reports = listed.json()["data"]
    saved = [item for item in reports if item["competitor"]["id"] == competitor_id]
    check("report listed", listed, 200, len(saved) == 1)
    if saved:
        report = client.get(f"{REPORTS}/{saved[0]['id']}")
        hidden = "quality_score" not in report.text
        check("read report, score hidden", report, 200, hidden)
        status = report.json()["data"].get("delivery_status")
        check(
            "report says whether it was emailed",
            report,
            200,
            status in {"sent", "pending", "not_sent"},
        )


def main() -> int:
    if not TOKEN:
        print("FAIL  SMOKE_TOKEN is not set (see scripts/smoke_token.py)")
        return 1

    name = f"Smoke {uuid.uuid4().hex[:8]}"
    body = {"name": name, "main_url": SITE}
    auth = {"Authorization": f"Bearer {TOKEN}"}

    with httpx.Client(base_url=BASE_URL, timeout=60) as anonymous:
        check("health", anonymous.get("/health"), 200)
        traced = anonymous.get("/health", headers={"X-Request-ID": "smoke-1"})
        echoed = traced.headers.get("x-request-id") == "smoke-1"
        check("request ID is echoed", traced, 200, echoed)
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
        check(
            "unsigned delivery call refused",
            anonymous.post(
                "/api/v1/jobs/report-delivery",
                json={"report_id": str(uuid.uuid4())},
            ),
            401,
        )
        check(
            "unsigned sweep call refused",
            anonymous.post("/api/v1/jobs/report-sweep", json={}),
            401,
        )
        check(
            "unsigned dispatch call refused",
            anonymous.post("/api/v1/jobs/schedule-dispatch", json={}),
            401,
        )
        check(
            "unsigned alert delivery call refused",
            anonymous.post(
                "/api/v1/jobs/alert-delivery", json={"alert_id": str(uuid.uuid4())}
            ),
            401,
        )
        check("alerts need a token", anonymous.get(ALERTS), 401)
        check("export needs a token", anonymous.get(f"{PROFILE}/export"), 401)
        check("account deletion needs a token", anonymous.delete(PROFILE), 401)
        check(
            "unsigned retention call refused",
            anonymous.post("/api/v1/jobs/retention", json={}),
            401,
        )
        check("admin logs need a token", anonymous.get(ADMIN_LOGS), 401)
        check("review list needs a token", anonymous.get(ADMIN_REVIEW), 401)
        # Never called with a token here: it would research every competitor.
        check("run now needs a token", anonymous.post(f"{SCHEDULE}/run-now"), 401)

    with httpx.Client(base_url=BASE_URL, timeout=60, headers=auth) as client:
        check("read profile", client.get(PROFILE), 200)
        exported = client.get(f"{PROFILE}/export")
        check("export my data", exported, 200, "quality_score" not in exported.text)
        # Never deleted with a token here: it may be a real account's.
        check("admin logs refused to a user", client.get(ADMIN_LOGS), 401)
        check("review list refused to a user", client.get(ADMIN_REVIEW), 401)
        check(
            "profile name cannot be null",
            client.patch(PROFILE, json={"first_name": None}),
            422,
        )

        check("read schedule", client.get(SCHEDULE), 200)
        check(
            "unknown time zone refused",
            client.patch(SCHEDULE, json={"timezone": "Mars/Olympus"}),
            422,
        )
        check(
            "weekday on a daily schedule refused",
            client.patch(
                SCHEDULE, json={"frequency": "daily", "day_of_week": "Friday"}
            ),
            422,
        )

        # A competitor belongs to a product. The user's own is used if there is
        # one, since a free plan allows only one.
        products = client.get(PRODUCTS)
        check("list products", products, 200)
        existing = products.json().get("data") or []
        if existing:
            body["product_id"] = existing[0]["id"]
        else:
            product = client.post(PRODUCTS, json={"name": name})
            check("add product", product, 201)
            if product.status_code != 201:
                return 1
            body["product_id"] = product.json()["data"]["id"]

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
        check("list reports", client.get(REPORTS), 200)
        searched = client.get(REPORTS, params={"q": "pricing"})
        check("search reports", searched, 200)
        check(
            "unknown report is not found", client.get(f"{REPORTS}/{uuid.uuid4()}"), 404
        )
        check(
            "rating an unknown report refused",
            client.post(f"{REPORTS}/{uuid.uuid4()}/feedback", json={"rating": 5}),
            404,
        )
        check("list alerts", client.get(ALERTS, params={"limit": 5}), 200)
        check("unknown alert is not found", client.get(f"{ALERTS}/{uuid.uuid4()}"), 404)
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
        if not existing:
            removed = client.delete(f"{PRODUCTS}/{body['product_id']}")
            check("delete product", removed, 204)

    print(f"\n{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
