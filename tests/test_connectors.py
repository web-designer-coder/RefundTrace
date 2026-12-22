import json
import time

import stripe

from service.connectors import stripe as stripe_connector
from service.connectors import zendesk


def test_real_stripe_signature_and_snapshot_mapping(monkeypatch):
    secret = "whsec_local_test"
    event = {
        "id": "evt_stripe_test_1",
        "type": "refund.updated",
        "created": int(time.time()),
        "data": {
            "object": {
                "id": "re_test_1",
                "charge": "ch_test_1",
                "status": "succeeded",
                "amount": 4200,
                "currency": "inr",
            }
        },
    }
    raw = json.dumps(event, separators=(",", ":"))
    header = stripe.WebhookSignature.generate_signature_header(raw, secret, int(time.time()))
    charge = {
        "id": "ch_test_1",
        "currency": "inr",
        "metadata": {"account_id": "acct_11", "obligation_id": "obl_0482"},
        "refunds": {
            "data": [{"id": "re_test_1", "amount": 4200, "status": "succeeded"}],
            "has_more": False,
        },
    }
    monkeypatch.setattr(stripe_connector, "_request", lambda *args, **kwargs: charge)
    result = stripe_connector.snapshot(
        {"raw": raw.encode(), "signature": header}, secret, "sk_test_synthetic"
    )
    assert result.event_id == "evt_stripe_test_1"
    assert result.attempts[0].provider_ref == "re_test_1"
    assert result.attempts[0].state == "succeeded"


def test_zendesk_adapter_reconciles_external_id_before_create(monkeypatch):
    monkeypatch.setattr(
        zendesk, "settings", lambda: ("https://example.zendesk.com/api/v2/", "a/token", "token")
    )
    calls = []

    class Reply:
        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            pass

        def json(self):
            return self.body

    def get(url, **kwargs):
        calls.append(("GET", kwargs.get("params")))
        return Reply({"tickets": []})

    def post(url, **kwargs):
        calls.append(("POST", kwargs["json"]))
        return Reply({"ticket": {"id": 765}})

    monkeypatch.setattr(zendesk.requests, "get", get)
    monkeypatch.setattr(zendesk.requests, "post", post)
    remote = zendesk.send_followup("approval-1", "123", "Refund follow-up", "Please review.")
    assert remote == "765"
    assert calls[0][1]["external_id"] == "refundtrace-approval-1"
    assert calls[1][1]["ticket"]["comment"]["public"] is False
    assert calls[1][1]["ticket"]["via_followup_source_id"] == 123
    monkeypatch.setattr(
        zendesk.requests, "get", lambda *args, **kwargs: Reply({"tickets": [{"id": 765}]})
    )
    assert zendesk.send_followup("approval-1", "123", "Refund follow-up", "Please review.") == "765"


def test_stripe_recovery_and_routing(monkeypatch):
    from service.api.integrations import stripe_routes

    routes = {
        name: {"secret": "whsec_" + name, "key": "sk_test_" + name} for name in ("shop", "other")
    }
    monkeypatch.setenv("STRIPE_TEST_ROUTES", json.dumps(routes))
    assert stripe_routes() == routes

    def fetch(path, key, query):
        assert key == routes["other"]["key"]
        if "starting_after" not in query:
            return {"has_more": True, "data": [{"type": "refund.created", "id": "new"}]}
        assert query["starting_after"] == "new"
        return {"has_more": False, "data": [{"type": "refund.failed", "id": "old"}]}

    monkeypatch.setattr(stripe_connector, "_request", fetch)
    assert [x["id"] for x in stripe_connector.recent_events(routes["other"]["key"], 10)] == [
        "old",
        "new",
    ]
