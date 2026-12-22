import pytest
from fastapi.testclient import TestClient

from service.api.main import app

client = TestClient(app)


def test_liveness_is_explicit_about_the_workspace():
    assert client.get("/healthz").json() == {"status": "ok", "mode": "local"}


def test_contract_and_synthetic_case():
    res = client.get("/v1/preview/0482")
    assert res.status_code == 200
    case = res.json()
    assert case["ticket"] == "0482"
    assert case["currency"] == "INR"
    assert case["amount_minor"] == 240000
    assert case["synthetic"] is True
    assert [e["id"] for e in case["events"]] == ["evt_71", "msg_09", "evt_72"]
    assert case["events"][1]["detail"] == "Your ₹2,400 refund went through."
    assert case["events"][0]["at"] < case["events"][1]["at"] < case["events"][2]["at"]


@pytest.mark.parametrize(
    ("key", "decision", "remaining"),
    [
        ("failure", "review", 240000),
        ("duplicate", "review", 240000),
        ("partial", "review", 150000),
        ("replaced", "superseded", 0),
        ("offline", "hold", None),
    ],
)
def test_acceptance_examples(key, decision, remaining):
    data = client.get("/v1/preview/0482").json()
    result = next(s for s in data["scenarios"] if s["key"] == key)
    assert result["expected"] == decision
    assert result["remaining_minor"] == remaining
    if remaining is not None:
        assert data["amount_minor"] - result["replacement_minor"] == remaining


def test_read_only_and_no_dynamic_file_lookup():
    assert client.get("/v1/preview/0000").status_code == 404
    assert client.post("/v1/preview/0482").status_code == 405
    assert set(app.openapi()["paths"]["/v1/preview/0482"]) == {"get"}
