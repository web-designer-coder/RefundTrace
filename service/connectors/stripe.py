"""Stripe test-mode webhook adapter. Secrets are read from process environment."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import stripe
from fastapi import HTTPException
from pydantic import ValidationError

from service.models import Snapshot

EVENT_TYPES = ("refund.created", "refund.updated", "refund.failed", "charge.refunded")


def _request(path: str, secret: str, query: dict | None = None):
    url = "https://api.stripe.com/v1/" + path
    if query:
        url += "?" + urlencode(query)
    req = Request(url, headers={"Authorization": "Bearer " + secret})
    try:
        with urlopen(req, timeout=8) as response:
            return json.loads(response.read())
    except (HTTPError, URLError, TimeoutError):
        raise HTTPException(503, "Stripe test API unavailable") from None


def snapshot(payload: dict, signing_secret: str, api_key: str):
    if not api_key.startswith("sk_test_"):
        raise HTTPException(503, "Stripe test mode requires an sk_test key")
    try:
        event = stripe.Webhook.construct_event(
            payload["raw"], payload["signature"], signing_secret, tolerance=300
        )
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(400, "Invalid Stripe webhook signature") from None
    return from_event(event.to_dict(), api_key)


def from_event(event, api_key):
    if event.get("livemode") or not api_key.startswith("sk_test_"):
        raise HTTPException(422, "Only test events supported")
    event_type = event["type"]
    if event_type not in EVENT_TYPES:
        raise HTTPException(422, "Unsupported Stripe event")
    obj = event["data"]["object"]
    charge_id = obj.get("charge") if event_type.startswith("refund.") else obj.get("id")
    if event_type.startswith("refund.") and isinstance(charge_id, dict):
        charge_id = charge_id.get("id")
    if not isinstance(charge_id, str) or not re.fullmatch(r"ch_[A-Za-z0-9_]+", charge_id):
        raise HTTPException(422, "Charge required")
    charge = _request("charges/" + charge_id, api_key, {"expand[]": "refunds"})
    if charge.get("livemode") or charge.get("id") != charge_id:
        raise HTTPException(422, "Invalid charge")
    refunds = charge.get("refunds", {}).get("data", [])
    if not refunds or charge.get("refunds", {}).get("has_more"):
        refunds = _request("refunds", api_key, {"charge": charge_id, "limit": 100}).get("data", [])
    metadata = charge.get("metadata") or {}
    required = ("obligation_id", "account_id")
    if any(not metadata.get(key) for key in required):
        raise HTTPException(422, "Stripe charge is missing obligation metadata")
    attempt_rows = []
    for refund in refunds:
        status = refund.get("status")
        state = (
            "succeeded"
            if status == "succeeded"
            else "failed"
            if status in ("failed", "canceled")
            else "pending"
        )
        attempt_rows.append(
            {"provider_ref": refund["id"], "amount_minor": refund["amount"], "state": state}
        )
    try:
        return Snapshot.model_validate(
            {
                "event_id": event["id"],
                "version": max(1, int(event["created"])),
                "occurred_at": event["created"],
                "account_id": metadata["account_id"],
                "obligation_id": metadata["obligation_id"],
                "currency": charge["currency"].upper(),
                "verified": True,
                "attempts": attempt_rows,
            }
        )
    except (KeyError, TypeError, ValueError, ValidationError):
        raise HTTPException(422, "Stripe event cannot be mapped to a refund obligation") from None


def recent_events(api_key, since):
    """Read all pages of the test event window, oldest first."""
    if not api_key.startswith("sk_test_"):
        raise HTTPException(503, "Test credentials required")
    params = {"limit": 100, "created[gte]": since}
    events = []
    while True:
        page = _request("events", api_key, params)
        events.extend(item for item in page["data"] if item["type"] in EVENT_TYPES)
        if not page["has_more"]:
            break
        params["starting_after"] = page["data"][-1]["id"]
    return reversed(events)
