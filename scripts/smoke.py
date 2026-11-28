"""
Smoke test: call a running app over HTTP, one OK/FAIL line per behaviour.

    BASE_URL=http://localhost:8000 SMOKE_TOKEN=<access token> python scripts/smoke.py

Adding the competitor visits its public website to discover pages. Nothing here
spends API credits or sends email.
"""

import os
import sys
import uuid

import httpx

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")
TOKEN = os.environ.get("SMOKE_TOKEN")
SITE = os.environ.get("SMOKE_SITE", "https://example.com")
COMPETITORS = "/api/v1/competitors"
UNWANTED = {"careers", "jobs", "contact", "login", "legal", "privacy", "terms"}

failures = 0


def check(
    label: str, response: httpx.Response, status: int, passes: bool = True
) -> None:
    global failures
    ok = response.status_code == status and passes
    failures += not ok
    detail = "" if ok else f"  got {response.status_code}: {response.text[:200]}"
    print(f"{'OK  ' if ok else 'FAIL'}  {status}  {label}{detail}")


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

    with httpx.Client(base_url=BASE_URL, timeout=60, headers=auth) as client:
        check("read profile", client.get("/api/v1/profile"), 200)
        check(
            "profile name cannot be null",
            client.patch("/api/v1/profile", json={"first_name": None}),
            422,
        )

        created = client.post(COMPETITORS, json=body)
        sources = (
            created.json()["data"]["sources"] if created.status_code == 201 else []
        )
        check(f"add competitor ({len(sources)} pages)", created, 201, bool(sources))
        if created.status_code != 201:
            return 1
        for source in sources:
            print(f"        page: {source['url']}")
        unwanted = [
            source["url"]
            for source in sources
            if UNWANTED.intersection(httpx.URL(source["url"]).path.split("/"))
        ]
        check("no careers, contact, login or legal pages", created, 201, not unwanted)
        url = f"{COMPETITORS}/{created.json()['data']['id']}"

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
        check("delete competitor", client.delete(url), 204)
        check("deleted competitor is gone", client.get(url), 404)

    print(f"\n{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
