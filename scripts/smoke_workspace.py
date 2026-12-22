"""Smoke the local Next-to-FastAPI path without printing development credentials."""

from pathlib import Path

import requests

BASE = "http://127.0.0.1:3100/api/v1"
credentials = Path("data/local/accounts.txt").read_text(encoding="ascii").splitlines()
user, password = next(line.split() for line in credentials if line.startswith("reviewer "))
session = requests.Session()
login = session.post(
    BASE + "/auth/login",
    json={"username": user, "password": password},
    headers={"Origin": "http://127.0.0.1:3100"},
    timeout=10,
)
login.raise_for_status()
session.headers.update(
    {
        "X-CSRF-Token": login.json()["csrf"],
        "Origin": "http://127.0.0.1:3100",
    }
)
queue = session.get(BASE + "/cases", timeout=10)
queue.raise_for_status()
items = queue.json()["items"]
if not items:
    raise SystemExit("Authenticated queue returned no seeded case.")
case = session.post(
    BASE + f"/cases/{items[0]['id']}/investigate",
    json={},
    timeout=25,
)
case.raise_for_status()
result = case.json()
if not result["citations"] or not result["human_review_required"]:
    raise SystemExit("Investigation did not return cited guidance for human review.")
session.post(BASE + "/auth/logout", timeout=10).raise_for_status()
print(
    f"Workspace smoke passed. Queue {len(items)} cases; investigation returned {len(result['citations'])} citations."
)
