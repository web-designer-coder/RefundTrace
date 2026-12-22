"""Zendesk ticketing adapter with a stable external ID for retry reconciliation."""

import os
from urllib.parse import urljoin

import requests
from dotenv import dotenv_values

from service.db import ROOT

_ENV = dotenv_values(ROOT / ".env")
TIMEOUT = 10


def settings():
    subdomain = os.getenv("ZENDESK_SUBDOMAIN") or _ENV.get("ZENDESK_SUBDOMAIN")
    email = os.getenv("ZENDESK_EMAIL") or _ENV.get("ZENDESK_EMAIL")
    token = os.getenv("ZENDESK_API_TOKEN") or _ENV.get("ZENDESK_API_TOKEN")
    if not all((subdomain, email, token)):
        return None
    return f"https://{subdomain}.zendesk.com/api/v2/", email + "/token", token


def send_followup(approval_id: str, source_ticket: str, subject: str, body: str):
    if not source_ticket.isdecimal():
        raise ValueError("The linked source ticket must use its Zendesk numeric ID")
    config = settings()
    if not config:
        return None
    base, user, token = config
    external_id = "refundtrace-" + approval_id
    auth = (user, token)
    existing = find_followup(approval_id)
    if existing:
        return existing
    response = requests.post(
        urljoin(base, "tickets.json"),
        json={
            "ticket": {
                "subject": subject[:200],
                "comment": {"body": body[:4000], "public": False},
                "via_followup_source_id": int(source_ticket),
                "external_id": external_id,
                "tags": ["refundtrace", "internal_followup"],
            }
        },
        auth=auth,
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return str(response.json()["ticket"]["id"])


def find_followup(approval_id: str):
    config = settings()
    if not config:
        return None
    base, user, token = config
    response = requests.get(
        urljoin(base, "tickets.json"),
        params={"external_id": "refundtrace-" + approval_id},
        auth=(user, token),
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    matches = response.json().get("tickets", [])
    return str(matches[0]["id"]) if matches else None
