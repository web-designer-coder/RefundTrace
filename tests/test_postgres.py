"""Real PostgreSQL integration tests in a unique, disposable database."""

import hashlib
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from service.api.app import create_app
from service.api.integrations import SECRET_FILE
from service.db import scope, settings
from service.setup import ACCOUNTS, migrate, seed
from service.worker import process_one


@pytest.fixture(scope="module")
def cluster():
    yield from database_fixture()


@pytest.fixture(scope="module")
def ai_cluster():
    yield from database_fixture()


@pytest.fixture
def ai_client(ai_cluster):
    with TestClient(create_app(ai_cluster[0], False)) as c:
        yield c


def database_fixture():
    name = "rt_test_" + uuid4().hex
    passwords = {user: uuid4().hex for user in ACCOUNTS}
    with psycopg.connect(**settings(owner=True), autocommit=True) as root:
        root.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with psycopg.connect(**settings(name, owner=True)) as conn:
                for _ in range(2):
                    migrate(conn)
                    seed(conn, passwords)
            yield name, passwords
        finally:
            root.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


@pytest.fixture
def client(cluster):
    with TestClient(create_app(cluster[0], False)) as c:
        yield c


def signin(c, cluster, user):
    c.cookies.clear()
    res = c.post("/v1/auth/login", json={"username": user, "password": cluster[1][user]})
    assert res.status_code == 200
    c.headers["X-CSRF-Token"] = res.json()["csrf"]
    return res.json()


def one(c, path):
    data = c.get(path)
    assert data.status_code == 200
    return data.json()


def test_isolation_and_sessions(client, cluster):
    c = client
    assert c.get("/v1/cases").status_code == 401
    assert (
        c.post("/v1/auth/login", json={"username": "reviewer", "password": "invalid"}).status_code
        == 401
    )
    signin(c, cluster, "reviewer")
    assert one(c, "/v1/cases?limit=1")["total"] == 4
    assert one(c, "/v1/cases?q=8231")["items"][0]["id"] == "0482"
    assert c.get("/v1/cases/1001").status_code == 404
    assert c.get("/v1/cases/1001/history").status_code == 404
    assert c.post("/v1/auth/logout", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert c.post("/v1/auth/logout", headers={"origin": "https://other.invalid"}).status_code == 403
    token = c.cookies["rt_session"]
    assert c.post("/v1/auth/logout").status_code == 204
    c.cookies.set("rt_session", token)
    assert c.get("/v1/auth/me").status_code == 401
    signin(c, cluster, "peer")
    assert one(c, "/v1/cases")["total"] == 1
    assert c.get("/v1/cases/0482").status_code == 404


def test_database_boundary(cluster):
    with psycopg.connect(**settings(cluster[0])) as conn:
        assert not conn.execute("SELECT * FROM ticket").fetchall()
        scope(conn, "other")
        assert len(conn.execute("SELECT * FROM ticket").fetchall()) == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("DELETE FROM audit_entry")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("INSERT INTO merchant_order VALUES ('shop','bad','bad')")


def test_revocation_and_expiration(client, cluster):
    signin(client, cluster, "peer")
    with psycopg.connect(**settings(cluster[0], owner=True), autocommit=True) as owner:
        try:
            owner.execute("UPDATE local_account SET enabled=false WHERE username='peer'")
            assert client.get("/v1/cases").status_code == 401
        finally:
            owner.execute("UPDATE local_account SET enabled=true WHERE username='peer'")
        owner.execute("UPDATE app_session SET expires_at=now() WHERE username='peer'")
        assert client.get("/v1/auth/me").status_code == 401


def test_racing_edits_and_audit(client, cluster):
    c = client
    signin(c, cluster, "reviewer")
    path = "/v1/cases/0471"
    rec = one(c, path)
    assert rec["remaining_minor"] == 150000
    rev = {"revision": rec["revision"]}
    assert c.post(path + "/actions/claim", json=rev).is_success
    assert one(c, "/v1/cases?mine=true")["total"] == 1
    assert c.patch(path + "/draft", json={**rev, "draft": "stale"}).status_code == 409

    def edit(n):
        return c.patch(
            path + "/draft", json={"revision": one_rev, "draft": f"changed {n}"}
        ).status_code

    one_rev = one(c, path)["revision"]
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(edit, [1, 2])) == [200, 409]
    rec = one(c, path)
    assert (
        c.post(
            path + "/notes", json={"revision": rec["revision"], "body": "Check receipt"}
        ).status_code
        == 201
    )
    assert one(c, path)["notes"][0]["body"] == "Check receipt"
    assert one(c, path + "/history")[-1]["action"] == "note_added"
    for action in ("reject", "release", "escalate"):
        assert c.post(
            path + "/actions/" + action, json={"revision": one(c, path)["revision"]}
        ).is_success
    rev = {"revision": one(c, path)["revision"]}
    assert c.post(path + "/actions/reopen", json=rev).status_code == 403
    signin(c, cluster, "approver")
    assert c.post(path + "/actions/reopen", json=rev).json()["state"] == "review"


def event(version=3, ref="second_0482", amount=90000):
    return {
        "event_id": f"evt_new_{version}",
        "version": version,
        "account_id": "acct_11",
        "currency": "INR",
        "obligation_id": "obl_0482",
        "verified": True,
        "occurred_at": "2026-12-03T00:00:00Z",
        "attempts": [
            {"provider_ref": "first_0482", "amount_minor": 240000, "state": "failed"},
            {"provider_ref": ref, "amount_minor": amount, "state": "succeeded"},
        ],
    }


def test_end_to_end_approval_and_deduplication(client, cluster):
    c = client
    path = "/v1/cases/0482"
    signin(c, cluster, "reviewer")

    def edit():
        res = c.patch(
            path + "/draft",
            json={
                "revision": one(c, path)["revision"],
                "draft": "Please review the remaining amount.",
            },
        )
        assert res.status_code == 200
        rec = res.json()
        return {
            **{key: rec[key] for key in ["revision", "draft_digest", "policy_version"]},
            "target": "0482",
        }

    def approve(body, key="request_a"):
        return c.post(path + "/approve", json=body, headers={"Idempotency-Key": key})

    old = edit()
    assert approve(old).status_code == 403
    assert c.post(path + "/events", json=event()).status_code == 403
    signin(c, cluster, "admin")
    assert approve(old).status_code == 403
    assert c.post(path + "/events", json={**event(), "account_id": "other"}).status_code == 409
    assert c.post(path + "/events", json={**event(), "currency": "USD"}).status_code == 422
    assert c.post(path + "/events", json=event()).json()["queued"]
    assert not c.post(path + "/events", json=event()).json()["queued"]
    assert c.post(path + "/events", json=event(amount=1)).status_code == 409
    signin(c, cluster, "approver")
    assert approve(old).status_code == 409
    with c.app.state.pool.connection() as conn:
        assert process_one(conn, "shop")
    rec = one(c, path)
    assert rec["draft"] is None and rec["remaining_minor"] == 150000
    assert approve(old).status_code == 409
    new = edit()
    assert approve({**new, "target": "wrong"}).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda key: approve(new, key), ["key1", "key2"]))
    assert sorted(r.status_code for r in results) == [200, 409]
    key = "key1" if results[0].is_success else "key2"
    assert approve(new, key).json()["status"] == "queued"
    assert len(one(c, path)["actions"]) == 1
    signin(c, cluster, "admin")
    full = event(4)
    full["attempts"].append({"provider_ref": "third", "state": "succeeded", "amount_minor": 150000})
    assert c.post(path + "/events", json=full).status_code == 202
    for payload in [None, event(1)]:
        if payload:
            assert c.post(path + "/events", json=payload).status_code == 202
        with c.app.state.pool.connection() as conn:
            assert process_one(conn, "shop")
    rec = one(c, path)
    assert rec["state"] == "superseded" and rec["remaining_minor"] == 0
    check = c.post(path + "/investigate", json={}).json()
    assert check["draft"] is None and check["plan"][-1] == "escalate_for_verification"
    assert rec["actions"][0]["status"] == "cancelled"
    assert rec["events"][-1]["result"] == "stale"


def test_durable_worker_restart(cluster):
    with TestClient(create_app(cluster[0], False)) as c:
        signin(c, cluster, "admin")
        create = {
            "order_id": "ordnew",
            "ticket_id": "tnew",
            "obligation_id": "obnew",
            "account_id": "acct_11",
            "amount_minor": 55000,
            "currency": "INR",
            "sent_at": "2026-12-02T00:00:00Z",
            "message": "Checking your request",
        }
        rec = c.post("/v1/cases", json=create)
        assert rec.status_code == 201
        assert c.post("/v1/cases", json=create).status_code == 409
        path = "/v1/cases/" + rec.json()["id"]
        job = {
            **event(7),
            "obligation_id": "obnew",
            "attempts": [{"provider_ref": "refnew", "state": "failed", "amount_minor": 55000}],
        }
        assert c.post(path + "/events", json=job).status_code == 202
        assert one(c, path)["pending"]
    with TestClient(create_app(cluster[0])) as c:
        signin(c, cluster, "reviewer")
        for _ in range(50):
            if not one(c, path)["pending"]:
                break
            time.sleep(0.1)
        assert one(c, path)["remaining_minor"] == 55000


def test_signed_webhook_integrity_and_replay(client, cluster):
    signin(client, cluster, "reviewer")
    signin(client, cluster, "admin")
    created = client.post(
        "/v1/cases",
        json={
            "order_id": "webhook-order",
            "ticket_id": "webhook-ticket",
            "obligation_id": "webhook-obligation",
            "account_id": "acct_11",
            "amount_minor": 55000,
            "currency": "INR",
            "sent_at": "2026-12-02T00:00:00Z",
            "message": "Synthetic webhook case",
        },
    )
    assert created.status_code == 201
    case_id = created.json()["id"]
    secret = SECRET_FILE.read_text(encoding="ascii").strip()
    snapshot = event(1)
    snapshot["obligation_id"] = "webhook-obligation"
    snapshot["attempts"] = [
        {"provider_ref": "webhook-ref", "amount_minor": 55000, "state": "failed"}
    ]
    payload = {"type": "refund_snapshot.updated", "data": {"object": snapshot}}
    raw = json.dumps(payload, separators=(",", ":")).encode()
    timestamp = int(time.time())
    signature = hmac.new(
        secret.encode(), str(timestamp).encode() + b"." + raw, hashlib.sha256
    ).hexdigest()
    header = f"t={timestamp},v1={signature}"
    endpoint = "/v1/webhooks/stripe-test"
    assert (
        client.post(endpoint, content=raw, headers={"Stripe-Signature": header}).status_code == 202
    )
    assert (
        client.post(endpoint, content=raw, headers={"Stripe-Signature": header}).json()["queued"]
        is False
    )
    assert (
        client.post(endpoint, content=raw + b" ", headers={"Stripe-Signature": header}).status_code
        == 400
    )
    old = f"t={timestamp - 301},v1={signature}"
    assert client.post(endpoint, content=raw, headers={"Stripe-Signature": old}).status_code == 400
    with client.app.state.pool.connection() as conn:
        assert process_one(conn, "shop")
    assert one(client, f"/v1/cases/{case_id}")["remaining_minor"] == 55000


def test_authenticated_stream_emits_audit_cursor(client, cluster):
    signin(client, cluster, "reviewer")
    assert client.get("/v1/stream?once=true").text == ": keepalive\n\n"
    assert client.get("/v1/stream?once=true&after=-1").status_code == 422
    assert (
        client.get("/v1/stream?once=true", headers={"Last-Event-ID": "invalid"}).status_code == 422
    )
    with client.stream("GET", "/v1/stream?after=0&once=true") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert "no-transform" in response.headers["cache-control"]
        chunk = next(response.iter_text())
        assert "event: case_update" in chunk


def test_monitoring_and_error_redaction(client, cluster, monkeypatch, caplog):
    import logging

    from service import workflow

    def fail(*args):
        raise RuntimeError("sensitive-example")

    signin(client, cluster, "reviewer")
    monkeypatch.setattr(workflow, "detail", fail)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        denied = client.post("/v1/auth/login", headers={"origin": "https://other.invalid"})
        assert denied.status_code == 403
        assert denied.headers["cache-control"] == "no-store"
        assert denied.headers["x-content-type-options"] == "nosniff"
        assert denied.headers["server-timing"].startswith("api;dur=")
        assert denied.headers["x-request-id"] in caplog.text
        failure = client.get("/v1/cases/0482")
        assert failure.status_code == 500
        assert failure.headers["x-request-id"] in caplog.text
        assert "RuntimeError" in caplog.text
        assert "sensitive-example" not in failure.text
    assert "sensitive-example" not in caplog.text


@pytest.mark.parametrize("mode", ["sim", "remote", "timeout"])
def test_helpdesk_simulator_completes_approved_outbox_once(client, cluster, mode, monkeypatch):
    from requests.exceptions import Timeout

    from service.connectors import zendesk

    monkeypatch.setattr(zendesk, "settings", lambda: mode != "sim")

    def send(*args):
        if mode == "timeout":
            raise Timeout()
        return "123"

    monkeypatch.setattr(zendesk, "send_followup", send)
    monkeypatch.setattr(zendesk, "find_followup", lambda key: "123")
    signin(client, cluster, "admin")
    case = client.post(
        "/v1/cases",
        json={
            "order_id": mode + "-order",
            "ticket_id": mode + "-ticket",
            "obligation_id": mode + "-obligation",
            "account_id": "acct_11",
            "amount_minor": 55000,
            "currency": "INR",
            "sent_at": "2026-12-02T00:00:00Z",
            "message": "Synthetic support message",
        },
    ).json()
    path = f"/v1/cases/{case['id']}"
    snapshot = {
        "event_id": mode + "-event",
        "version": 1,
        "account_id": "acct_11",
        "obligation_id": mode + "-obligation",
        "currency": "INR",
        "verified": True,
        "occurred_at": "2026-12-02T01:00:00Z",
        "attempts": [{"provider_ref": mode + "-payment", "amount_minor": 55000, "state": "failed"}],
    }
    assert client.post(path + "/events", json=snapshot).status_code == 202
    with client.app.state.pool.connection() as conn:
        assert process_one(conn, "shop")
    signin(client, cluster, "reviewer")
    rec = one(client, path)
    rec = client.patch(
        path + "/draft",
        json={"revision": rec["revision"], "draft": "Please confirm the failed refund."},
    ).json()
    signin(client, cluster, "approver")
    approval = {key: rec[key] for key in ("revision", "draft_digest", "policy_version")}
    approval["target"] = case["ticket_id"]
    assert (
        client.post(
            path + "/approve", json=approval, headers={"Idempotency-Key": mode + "-approve"}
        ).status_code
        == 200
    )
    signin(client, cluster, "reviewer")
    assert client.post("/v1/simulator/helpdesk/dispatch").status_code == 403
    signin(client, cluster, "admin")
    sent = client.post("/v1/simulator/helpdesk/dispatch")
    if mode == "timeout":
        assert sent.status_code == 502
        action = one(client, path)["actions"][0]
        assert action["status"] == "unknown"
        url = "/v1/helpdesk/reconcile/" + action["id"]
        assert client.post(url).json()["reconciled"] is True
        assert client.post(url).json()["reconciled"] is False
    else:
        assert sent.status_code == 200 and sent.json()["simulated"] == (mode == "sim")
    assert one(client, path)["state"] == "linked"
    assert one(client, path)["actions"][0]["status"] == "sent"
    assert client.post("/v1/simulator/helpdesk/dispatch").json()["status"] == "empty"


def test_assistant_requires_session_and_leaves_case_unchanged(client, cluster):
    endpoint = "/v1/cases/assist"
    assert client.post(endpoint, json={"message": "Where is the refund?"}).status_code == 401
    signin(client, cluster, "reviewer")
    before = one(client, "/v1/cases/0482")
    result = client.post(
        endpoint, json={"message": "The refund failed after support told me it completed."}
    )
    assert result.status_code == 200
    body = result.json()
    assert body["predicted_intent"] == "refund_failed"
    assert body["citations"] and body["policy_version"]
    after = one(client, "/v1/cases/0482")
    assert after["revision"] == before["revision"]
    assert after["draft"] == before["draft"]


@pytest.mark.parametrize(
    "text",
    [
        "[]",
        "null",
        "broken",
        '{"finding":"x","draft":"y","citations":["fake"]}',
        '{"finding":"x","draft":"y","citations":[{}]}',
    ],
)
def test_bad_model_output_fails_closed(ai_client, ai_cluster, monkeypatch, text):
    signin(ai_client, ai_cluster, "reviewer")
    monkeypatch.setattr("service.api.cases.generate_investigation", lambda payload: {"text": text})
    path = "/v1/cases/0482"
    result = ai_client.post(path + "/investigate", json={}).json()
    assert result["finding"] == one(ai_client, path)["reason"]
    assert result["draft"] is None and result["human_review_required"]
    assert not result["llm"]["enabled"]


def test_case_investigation_returns_cited_read_only_fallback(ai_client, ai_cluster):
    signin(ai_client, ai_cluster, "reviewer")
    before = one(ai_client, "/v1/cases/0482")
    result = ai_client.post("/v1/cases/0482/investigate", json={})
    assert result.status_code == 200
    investigation = result.json()
    assert investigation["human_review_required"] is True
    assert investigation["citations"]
    assert investigation["finding"]
    assert investigation["llm"]["enabled"] is False
    after = one(ai_client, "/v1/cases/0482")
    assert after["revision"] == before["revision"]


def test_cited_model_output_still_requires_human_review(ai_client, ai_cluster, monkeypatch):
    signin(ai_client, ai_cluster, "reviewer")
    path = "/v1/cases/0482"
    original = one(ai_client, path)

    def generated(payload):
        source = next(item for item in payload["sources"] if item["id"].startswith("attempt:"))
        return {
            "usage": None,
            "text": json.dumps(
                {
                    "finding": "Review the provider attempt.",
                    "draft": "We are checking the provider record.",
                    "citations": [source["id"]],
                }
            ),
        }

    def false_claim(payload):
        output = generated(payload)
        body = json.loads(output["text"])
        body["draft"] = "Your money was received in full."
        return {"text": json.dumps(body), "usage": None}

    monkeypatch.setattr("service.api.cases.generate_investigation", false_claim)
    assert ai_client.post(path + "/investigate", json={}).json()["draft"] is None
    monkeypatch.setattr("service.api.cases.generate_investigation", generated)
    result = ai_client.post(path + "/investigate", json={}).json()
    assert result["human_review_required"] and result["llm"]["enabled"]
    assert len(result["citations"]) == 1
    assert result["citations"][0]["id"].startswith("attempt:")
    assert one(ai_client, path)["draft"] == original["draft"]
    assert one(ai_client, path)["revision"] == original["revision"]


def test_pending_payment_prevents_delivery(client, cluster, monkeypatch):
    monkeypatch.setattr("service.connectors.zendesk.settings", lambda: None)
    c = client
    mode = "pending"
    signin(client, cluster, "admin")
    case = client.post(
        "/v1/cases",
        json={
            "order_id": mode + "-order",
            "ticket_id": mode + "-ticket",
            "obligation_id": mode + "-obligation",
            "account_id": "acct_11",
            "amount_minor": 55000,
            "currency": "INR",
            "sent_at": "2026-12-02T00:00:00Z",
            "message": "Synthetic support message",
        },
    ).json()
    path = f"/v1/cases/{case['id']}"
    snapshot = {
        "event_id": mode + "-event",
        "version": 1,
        "account_id": "acct_11",
        "obligation_id": mode + "-obligation",
        "currency": "INR",
        "verified": True,
        "occurred_at": "2026-12-02T01:00:00Z",
        "attempts": [{"provider_ref": mode + "-payment", "amount_minor": 55000, "state": "failed"}],
    }
    assert client.post(path + "/events", json=snapshot).status_code == 202
    with client.app.state.pool.connection() as conn:
        assert process_one(conn, "shop")
    snapshot.update(
        version=2,
        event_id="pending-paid",
        attempts=[
            *snapshot["attempts"],
            {"provider_ref": "replacement-paid", "amount_minor": 55000, "state": "succeeded"},
        ],
    )
    signin(c, cluster, "reviewer")
    rec = one(c, path)
    rec = c.patch(
        path + "/draft",
        json={"revision": rec["revision"], "draft": "Please check the failed refund."},
    ).json()
    signin(c, cluster, "approver")
    approval = {k: rec[k] for k in ("revision", "draft_digest", "policy_version")}
    approval["target"] = rec["ticket_id"]
    assert (
        c.post(
            path + "/approve", json=approval, headers={"Idempotency-Key": "pending-replacement"}
        ).status_code
        == 200
    )
    signin(c, cluster, "admin")
    assert c.post(path + "/events", json=snapshot).status_code == 202
    assert one(c, path)["pending"]
    assert c.post("/v1/simulator/helpdesk/dispatch").json()["status"] == "deferred"
    with c.app.state.pool.connection() as conn:
        assert process_one(conn, "shop")
    assert one(c, path)["actions"][0]["status"] == "cancelled"
    assert c.post("/v1/simulator/helpdesk/dispatch").json()["status"] == "empty"


def test_admin_controls_and_paged_totals(client, cluster):
    c = client
    signin(c, cluster, "reviewer")
    assert c.get("/v1/admin/workspace").status_code == 403
    signin(c, cluster, "admin")
    settings = c.get("/v1/admin/workspace").json()
    assert all(m["actor_id"] != "peer" for m in settings["members"])
    for name, status in [("peer", 404), ("admin", 403), ("reviewer", 200)]:
        assert (
            c.put(
                "/v1/admin/members/" + name, json={"role": "reviewer", "active": True}
            ).status_code
            == status
        )
    policy = {
        "version": settings["policy"]["version"],
        "guidance": "Inspect the latest provider event.",
    }
    version = c.put("/v1/admin/policy", json=policy).json()["version"]
    assert c.put("/v1/admin/policy", json=policy).status_code == 409
    assert one(c, "/v1/cases/0482")["policy_version"] == version
    for n in range(26):
        key = f"paged-{n}"
        assert (
            c.post(
                "/v1/cases",
                json={
                    "order_id": key,
                    "ticket_id": key,
                    "obligation_id": key,
                    "account_id": "acct_11",
                    "amount_minor": 4000,
                    "currency": "INR",
                    "sent_at": "2026-12-02T00:00:00Z",
                    "message": "Please check the refund.",
                },
            ).status_code
            == 201
        )
    data = c.get("/v1/cases?q=paged-&offset=25").json()
    assert data["total"] == 26 and len(data["items"]) == 1
    assert data["items"][0]["ticket_id"] == "paged-0"
    assert c.get("/v1/cases?q=paged-0").json()["total"] == 1


def test_signed_provider_binds_route_to_tenant(ai_client, ai_cluster, monkeypatch):
    import time

    import stripe

    routes = {
        name: {"secret": "whsec_test_" + name, "key": "sk_test_" + name}
        for name in ("shop", "other")
    }
    monkeypatch.setenv("STRIPE_TEST_ROUTES", json.dumps(routes))
    payload = json.dumps(
        {
            "id": "evt_bound",
            "type": "refund.updated",
            "created": int(time.time()),
            "data": {"object": {"charge": "ch_demo"}},
        }
    )

    def lookup(path, key, query):
        return {
            "id": "ch_demo",
            "currency": "inr",
            "metadata": {"account_id": "acct_22", "obligation_id": "obl_1001"},
            "refunds": {"data": [{"id": "re_demo", "status": "failed", "amount": 32000}]},
        }

    monkeypatch.setattr("service.connectors.stripe._request", lookup)

    def post(name):
        header = stripe.WebhookSignature.generate_signature_header(
            payload, routes[name]["secret"], int(time.time())
        )
        return ai_client.post(
            "/v1/webhooks/stripe", content=payload, headers={"Stripe-Signature": header}
        )

    assert post("shop").status_code == 404
    assert post("other").json()["queued"]
    assert not post("other").json()["queued"]
    signin(ai_client, ai_cluster, "peer")
    assert one(ai_client, "/v1/cases/1001")["pending"]


def test_policy_change_blocks_approved_delivery(client, cluster, monkeypatch):
    monkeypatch.setattr("service.connectors.zendesk.settings", lambda: None)
    path = "/v1/cases/0471"
    signin(client, cluster, "approver")
    rec = one(client, path)
    rec = client.patch(
        path + "/draft", json={"revision": rec["revision"], "draft": "Reviewing the evidence."}
    ).json()
    approval = {k: rec[k] for k in ("revision", "draft_digest", "policy_version")}
    approval["target"] = rec["ticket_id"]
    assert (
        client.post(
            path + "/approve", json=approval, headers={"Idempotency-Key": "policy-check"}
        ).status_code
        == 200
    )
    signin(client, cluster, "admin")
    assert (
        client.put(
            "/v1/admin/policy",
            json={
                "version": rec["policy_version"],
                "guidance": "Check settlement evidence before dispatch.",
            },
        ).status_code
        == 200
    )
    assert client.post("/v1/simulator/helpdesk/dispatch").json()["status"] == "cancelled"
    assert one(client, path)["state"] == "review"
