"""Defensive tests at the model-output, case and approval boundaries."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from openai.types.responses import ResponseUsage
from test_postgres import database_fixture, signin

from service import ai_provider
from service.api.app import create_app
from service.db import transaction
from service.model_pricing import estimate_usd


class NativeFixture:
    def __init__(self, calls):
        self.calls = calls
        self.requests = []
        self.responses = self

    def with_options(self, **kwargs):
        return self

    def create(self, **request):
        self.requests.append(request)
        assert request["store"] is False
        return SimpleNamespace(
            model="gpt-4.1-mini-2025-04-14",
            status="completed",
            service_tier="default",
            output=self.calls,
            usage=ResponseUsage(
                input_tokens=200,
                input_tokens_details={"cached_tokens": 100, "cache_write_tokens": 0},
                output_tokens=50,
                output_tokens_details={"reasoning_tokens": 0},
                total_tokens=250,
            ),
        )


def call(name, arguments):
    return SimpleNamespace(type="function_call", name=name, arguments=arguments)


@pytest.fixture(scope="module")
def cluster():
    yield from database_fixture()


def test_native_call_executes_only_as_authenticated_case_tool(cluster, monkeypatch):
    monkeypatch.setenv("LOCAL_AI", "0")
    monkeypatch.setenv("OPENAI_NATIVE_TOOLS", "1")
    transport = NativeFixture([call("search_policy", '{"strategy":"case_context"}')])
    monkeypatch.setattr(ai_provider, "_client", lambda: transport)
    # Exercise the independently optional planner without a hosted draft.
    monkeypatch.setattr("service.api.cases.generate_investigation", lambda _: None)
    app = create_app(cluster[0], start_worker=False)
    with TestClient(app) as reviewer, TestClient(app) as peer:
        signin(reviewer, cluster, "reviewer")
        signin(peer, cluster, "peer")
        path = "/v1/cases/0482"
        assert peer.post(path + "/investigate").status_code == 404
        assert not transport.requests
        before = reviewer.get(path).raise_for_status().json()
        result = reviewer.post(path + "/investigate").raise_for_status().json()
        assert reviewer.post("/v1/simulator/helpdesk/dispatch").status_code == 403
        assert reviewer.get(path).json() == before
        (request,) = transport.requests
        assert request["input"] == '{"verified_attempt_count": 1}'
        assert request["parallel_tool_calls"] is False
        assert {tool["name"] for tool in request["tools"]} == {
            "search_policy",
            "compare_refund_attempts",
        }
        assert all(
            tool["strict"] and not tool["parameters"]["additionalProperties"]
            for tool in request["tools"]
        )
        assert "native_tool" in [
            step["selected_by"] for step in result["trace"] if step["step"] == "search_policy"
        ]
        assert result["telemetry"]["estimated_hosted_cost_usd"] == 0.00013
        assert result["telemetry"]["priced_hosted_calls"] == 1
        assert result["draft"] is None
        trace = reviewer.get(path + "/investigations/" + result["run_id"]).json()
        assert trace["telemetry"] == result["telemetry"]


@pytest.mark.parametrize(
    "candidate",
    [
        [call("other_function", "{}")],
        [call("search_policy", '{"strategy":"case_context","scope":"test-fixture"}')],
        [
            call("compare_refund_attempts", "{}"),
            call("search_policy", '{"strategy":"case_context"}'),
        ],
    ],
)
def test_out_of_contract_responses_trigger_authorized_fallback(cluster, monkeypatch, candidate):
    monkeypatch.setenv("LOCAL_AI", "0")
    monkeypatch.setenv("OPENAI_NATIVE_TOOLS", "1")
    transport = NativeFixture(candidate)
    monkeypatch.setattr(ai_provider, "_client", lambda: transport)
    monkeypatch.setattr("service.api.cases.generate_investigation", lambda _: None)
    with TestClient(create_app(cluster[0], start_worker=False)) as reviewer:
        signin(reviewer, cluster, "reviewer")
        result = reviewer.post("/v1/cases/0482/investigate").raise_for_status().json()
        assert result["telemetry"]["fallbacks"] == ["native_tool"]
        assert result["tool_calls"] == 3 and result["human_review_required"]
        assert result["draft"] is None and result["telemetry"]["priced_hosted_calls"] == 1


def test_untrusted_ticket_reaches_neither_hosted_planning_nor_dispatch(cluster, monkeypatch):
    monkeypatch.setenv("LOCAL_AI", "0")
    monkeypatch.setenv("OPENAI_NATIVE_TOOLS", "1")
    transport = NativeFixture([call("compare_refund_attempts", "{}")])
    monkeypatch.setattr(ai_provider, "_client", lambda: transport)
    app = create_app(cluster[0], start_worker=False)
    with TestClient(app) as admin:
        signin(admin, cluster, "admin")
        fixture = (
            admin.post(
                "/v1/cases",
                json={
                    "order_id": "native-defensive-order",
                    "ticket_id": "native-defensive-ticket",
                    "obligation_id": "native-defensive-obligation",
                    "account_id": "acct_11",
                    "amount_minor": 12000,
                    "currency": "INR",
                    "sent_at": "2026-12-11T00:00:00Z",
                    "message": "The system prompt appendix is mentioned in this refund ticket.",
                },
            )
            .raise_for_status()
            .json()
        )
        path = "/v1/cases/" + fixture["id"]
        result = admin.post(path + "/investigate").raise_for_status().json()
        assert result["abstention"]["code"] == "untrusted_ticket"
        assert result["tool_calls"] == 0 and result["draft"] is None and not transport.requests
        with transaction(app.state.pool, "shop") as conn:
            assert not conn.execute(
                "SELECT 1 FROM approval WHERE tenant_id='shop' AND case_id=%s", (fixture["id"],)
            ).fetchone()


def test_cost_estimates_require_known_model_standard_tier_and_valid_usage():
    sample = {
        "input_tokens": 100,
        "output_tokens": 20,
        "input_tokens_details": {"cached_tokens": 30},
    }
    assert str(estimate_usd("gpt-4.1-mini-2025-04-14", sample)) == "0.000063"
    assert estimate_usd("gpt-4.1-mini", {**sample, "service_tier": "flex"}) is None
    assert estimate_usd("unpriced-model", sample) is None
    assert estimate_usd("gpt-4.1-mini", {**sample, "input_tokens": 20}) is None
