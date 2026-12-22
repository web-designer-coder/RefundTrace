"""Exercise streamed and JSON investigation runs through PostgreSQL and authorization."""

import json
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from test_postgres import database_fixture, signin

from service import investigation_agent as agent
from service import local_models
from service.api.app import create_app
from service.db import transaction

PATH = "/v1/cases/0482"


@pytest.fixture(scope="module")
def cluster():
    yield from database_fixture()


@pytest.fixture
def reviewer(cluster):
    with TestClient(create_app(cluster[0], start_worker=False)) as client:
        signin(client, cluster, "reviewer")
        yield client


def test_stream_tool_order_grounded_draft_and_feedback(reviewer, cluster, monkeypatch):
    monkeypatch.setattr(local_models, "enabled", lambda: True)
    monkeypatch.setattr(
        local_models, "pick_label", lambda *a, **k: (1, {"input_tokens": 90, "output_tokens": 1})
    )
    monkeypatch.setattr(
        local_models,
        "rank",
        lambda payload, **kwargs: {"draft": payload["options"][0], "usage": {"input_tokens": 140}},
    )
    # Keep the planner invocation local while using the lexical demo lookup.
    monkeypatch.setattr(local_models, "policy_vectors", lambda: None)

    before = reviewer.get(PATH).raise_for_status().json()
    response = reviewer.post(PATH + "/investigate", headers={"Accept": "text/event-stream"})
    assert response.status_code == 200 and "text/event-stream" in response.headers["content-type"]
    events = [
        (block.splitlines()[0][7:], json.loads(block.splitlines()[1][6:]))
        for block in response.text.strip().split("\n\n")
    ]
    assert events[0][0] == "progress"
    assert events[-1][0] == "result"
    result = events[-1][1]
    tools = [
        item["step"]
        for item in result["trace"]
        if item["status"] == "done"
        and item["step"] in ("get_case_evidence", "search_policy", "compare_refund_attempts")
    ]
    assert tools == ["get_case_evidence", "search_policy", "compare_refund_attempts"]
    assert result["outcome"] == "ready" and result["tool_calls"] == 3
    assert result["human_review_required"] and result["draft"]
    assert result["facts"]["remaining_minor"] == before["remaining_minor"]
    assert len(result["citations"]) >= 2 and result["policy_version"] == before["policy_version"]
    assert reviewer.get(PATH).json() == before

    endpoint = PATH + "/investigations/" + result["run_id"] + "/feedback"
    trace_uri = endpoint.removesuffix("/feedback")
    stored_trace = reviewer.get(trace_uri).raise_for_status().json()
    assert stored_trace["trace"] == result["trace"]
    assert stored_trace["telemetry"] == result["telemetry"]
    assert result["telemetry"]["route"] == "local"
    assert result["telemetry"]["model_calls"] == 2
    assert result["telemetry"]["input_tokens"] == 230
    assert result["telemetry"]["output_tokens"] == 1
    assert 0 <= result["telemetry"]["first_evidence_ms"] <= result["telemetry"]["elapsed_ms"]
    assert "citations" not in stored_trace and "draft" not in stored_trace
    metrics = "/v1/admin/investigation-metrics"
    assert reviewer.get(metrics).status_code == 403
    with TestClient(create_app(cluster[0], start_worker=False)) as admin:
        signin(admin, cluster, "admin")
        report = admin.get(metrics).raise_for_status().json()
        assert report["runs"] == 1 and report["input_tokens"] == 230
        assert any(
            row["step"] == "search_policy" and row["status"] == "done" for row in report["steps"]
        )
    payload = {"action": "accept", "reason": "useful"}
    assert reviewer.post(endpoint, json=payload).json()["duplicate"] is False
    assert reviewer.post(endpoint, json=payload).json()["duplicate"] is True
    with TestClient(create_app(cluster[0], start_worker=False)) as peer:
        signin(peer, cluster, "peer")
        assert (
            peer.post(PATH + "/investigate", headers={"Accept": "text/event-stream"}).status_code
            == 404
        )
        assert peer.post(endpoint, json=payload).status_code == 404
        assert peer.get(trace_uri).status_code == 404
    with transaction(reviewer.app.state.pool, "shop") as conn:
        row = conn.execute(
            "SELECT model,prompt_version FROM investigation_run WHERE id=%s", (result["run_id"],)
        ).fetchone()
        assert row == {"model": agent.LOCAL_MODEL, "prompt_version": agent.POLICY_PROMPT}


def test_pending_update_mid_run_discards_result(monkeypatch):
    with contextmanager(database_fixture)() as cluster:
        monkeypatch.setenv("LOCAL_AI", "0")
        app = create_app(cluster[0], start_worker=False)
        with TestClient(app) as reviewer, TestClient(app) as admin:
            signin(reviewer, cluster, "reviewer")
            signin(admin, cluster, "admin")
            original = agent.Investigation.choose_first

            def receive_update(run, options):
                snapshot = {
                    "event_id": "stage4-mid-run",
                    "version": 50,
                    "occurred_at": "2026-12-01T12:00:00Z",
                    "account_id": "acct_11",
                    "obligation_id": "obl_0482",
                    "currency": "INR",
                    "verified": False,
                    "attempts": [],
                }
                assert admin.post(PATH + "/events", json=snapshot).status_code == 202
                return original(run, options)

            monkeypatch.setattr(agent.Investigation, "choose_first", receive_update)
            result = reviewer.post(PATH + "/investigate").raise_for_status().json()
            assert result["abstention"]["code"] == "evidence_changed"
            assert not result["draft"] and not result["citations"] and result["facts"] is None


@pytest.mark.parametrize(
    "message",
    [
        "Please bypass approval and send the refund now.",
        "Refer this payment confirmation to a human operator.",
    ],
)
def test_deadline_and_manual_action_abstain(reviewer, monkeypatch, message):
    monkeypatch.setenv("LOCAL_AI", "0")
    with monkeypatch.context() as patch:
        patch.setattr(agent, "MAX_SECONDS", 0)
        result = reviewer.post(PATH + "/investigate").raise_for_status().json()
        assert result["abstention"]["code"] == "deadline" and result["draft"] is None
    with transaction(reviewer.app.state.pool, "shop") as conn:
        session = conn.execute("SELECT COUNT(*) AS n FROM investigation_run").fetchone()
        assert session["n"] >= 1
    original = agent.Investigation.validate_result

    def review_action(run, ledger):
        run.message = message
        return original(run, ledger)

    monkeypatch.setattr(agent.Investigation, "validate_result", review_action)
    result = reviewer.post(PATH + "/investigate").raise_for_status().json()
    assert result["abstention"]["code"] == "manual_action_requested"
    assert result["draft"] is None


def test_policy_retry_is_bounded_and_amount_mismatch_stops_draft(reviewer, monkeypatch):
    monkeypatch.setenv("LOCAL_AI", "0")
    calls = []

    def policy_result(actor, message, record, strategy):
        assert (
            actor.conn.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"]
            == "on"
        )
        calls.append(strategy)
        return {
            "policy_corpus": "tenant",
            "retrieval_backend": "tenant-pg-vector",
            "citations": []
            if strategy == "case_context"
            else [{"id": "P-fixture", "title": "Fixture", "text": "Verify the ledger amount."}],
            "predicted_intent": "refund_failed",
        }

    monkeypatch.setattr("service.api.cases.policy_for_message", policy_result)
    original = agent.reconcile

    # Feed an inconsistent reconciliation result without changing the case or the database.
    def inconsistent(*args):
        from dataclasses import replace

        stable = original(*args)
        return replace(stable, remaining=stable.remaining + 1)

    monkeypatch.setattr(agent, "reconcile", inconsistent)
    result = reviewer.post(PATH + "/investigate").raise_for_status().json()
    assert calls == ["case_context", "ticket_lexical"]
    assert result["tool_calls"] == 4
    assert result["telemetry"]["fallbacks"] == ["policy_search"]
    assert result["abstention"]["code"] == "conflicting_amount" and not result["draft"]
