"""Verify that a quarantined event can be recovered without changing its identity."""

import pytest
from fastapi.testclient import TestClient
from test_postgres import database_fixture, signin

from service import worker
from service.api.app import create_app
from service.db import scope


@pytest.fixture
def cluster():
    yield from database_fixture()


@pytest.mark.parametrize("advance_case", [False, True])
def test_replay_recovers_or_fences_a_quarantined_snapshot(cluster, monkeypatch, advance_case):
    app = create_app(cluster[0], start_worker=False)
    case = "/v1/cases/0482"
    snapshot = {
        "event_id": "recover-0482",
        "version": 3,
        "account_id": "acct_11",
        "obligation_id": "obl_0482",
        "currency": "INR",
        "verified": True,
        "occurred_at": "2026-12-03T00:00:00Z",
        "attempts": [{"provider_ref": "first_0482", "amount_minor": 240000, "state": "failed"}],
    }
    path = "/v1/admin/connector-events/recover-0482"
    params = {"connector": "local:acct_11"}
    headers = {"Idempotency-Key": "recover-0482-command"}
    with TestClient(app) as admin, TestClient(app) as partner, TestClient(app) as reviewer:
        signin(admin, cluster, "admin")
        signin(partner, cluster, "partner_admin")
        signin(reviewer, cluster, "reviewer")
        assert admin.post(case + "/events", json=snapshot).status_code == 202

        def unavailable(*_):
            raise OSError("Synthetic temporary processing outage")

        def process():
            with app.state.pool.connection() as conn:
                scope(conn, "shop")
                conn.execute("UPDATE inbox SET available_at=now() WHERE processed_at IS NULL")
                assert worker.process_one(conn, "shop")

        with monkeypatch.context() as fault:
            fault.setattr(worker, "apply_snapshot", unavailable)
            for _ in range(3):
                process()
        dead = admin.get(path, params=params).raise_for_status().json()
        assert dead["failure_code"] == "processing_failed" and dead["result"] == "dead"
        assert "body" not in dead
        assert partner.get(path, params=params).status_code == 404
        assert reviewer.post(path + "/replay", params=params, headers=headers).status_code == 403
        assert partner.post(path + "/replay", params=params, headers=headers).status_code == 404
        if advance_case:
            newer = {**snapshot, "version": 4, "event_id": "recover-newer"}
            admin.post(case + "/events", json=newer).raise_for_status()
            process()
        revision = admin.get(case).json()["revision"]
        replay = admin.post(path + "/replay", params=params, headers=headers).raise_for_status()
        assert replay.json() == {"replay_number": 1, "duplicate": False}
        assert (
            admin.post(
                path + "/replay", params=params, headers={"Idempotency-Key": "other-command"}
            ).status_code
            == 409
        )
        process()
        done = admin.get(path, params=params).raise_for_status().json()
        assert done["result"] == ("stale" if advance_case else "applied")
        assert done["event_id"] == snapshot["event_id"] and done["failure_code"] is None
        assert admin.post(path + "/replay", params=params, headers=headers).json() == {
            "replay_number": 1,
            "duplicate": True,
        }
        recovered = admin.get(case).json()
        assert recovered["revision"] == revision + (0 if advance_case else 1)
        assert recovered["state"] == "review"
        assert (
            len([item for item in recovered["events"] if item["event_id"] == snapshot["event_id"]])
            == 1
        )
