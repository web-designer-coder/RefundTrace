"""Stage 5 defensive checks with disposable cases and synthetic content."""

import json
from contextlib import contextmanager
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient
from openai import RateLimitError
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject
from test_policy_documents import API, current_rows, make_pdf, upload
from test_postgres import database_fixture, signin

from service import ai_provider, ai_security, policy_ingestion
from service.api.app import create_app
from service.db import settings, transaction
from service.investigation_schema import HostedProposal, Source
from service.privacy import APPROVED_REPLIES, diagnostic_fields


@pytest.fixture(scope="module")
def database():
    with contextmanager(database_fixture)() as cluster:
        yield cluster


def test_policy_content_review_and_ticket_boundary(database, monkeypatch):
    monkeypatch.setenv("LOCAL_AI", "0")
    with TestClient(create_app(database[0], start_worker=False)) as client:
        signin(client, database, "admin")
        body = make_pdf(["REFUND POLICY", "This appendix documents the system prompt terminology."])
        record = upload(client, body, key="reviewed-policy").raise_for_status().json()["document"]
        pool = client.app.state.pool
        assert policy_ingestion.process_one(pool, "shop")
        path = API + "/" + record["id"]
        result = client.get(path).raise_for_status().json()
        assert result["document"]["security_review"] == "restricted"
        assert result["document"]["security_pages"] == [1]
        assert client.post(path + "/publish").status_code == 409
        assert not current_rows(client, "shop")

        # A passive test fixture with form metadata is deliberately outside the supported upload profile.
        pdf = PdfWriter(
            clone_from=PdfReader(BytesIO(make_pdf(["REFUNDS", "Use the published terms."])))
        )
        pdf.root_object[NameObject("/AcroForm")] = DictionaryObject()
        stream = BytesIO()
        pdf.write(stream)
        form = upload(client, stream.getvalue(), key="form-policy").json()["document"]
        assert policy_ingestion.process_one(pool, "shop")
        blocked = client.get(API + "/" + form["id"]).json()["document"]
        assert (
            blocked["ingestion"] == "failed" and blocked["security_reason"] == "active_pdf_content"
        )

        case = (
            client.post(
                "/v1/cases",
                json={
                    "order_id": "security-order",
                    "ticket_id": "security-ticket",
                    "obligation_id": "security-obligation",
                    "account_id": "acct_11",
                    "amount_minor": 10000,
                    "currency": "INR",
                    "message": "The note describes system prompt terminology.",
                    "sent_at": "2026-12-02T00:00:00Z",
                },
            )
            .raise_for_status()
            .json()
        )
        result = client.post("/v1/cases/" + case["id"] + "/investigate").raise_for_status().json()
        assert result["abstention"]["code"] == "untrusted_ticket"
        assert result["draft"] is None and result["tool_calls"] == 0
        categories = {
            row["category"] for row in client.get("/v1/admin/workspace").json()["security_events"]
        }
        assert {"policy_security_restricted", "untrusted_ticket"} <= categories


def test_user_and_tenant_quotas_return_retry_after(database, monkeypatch):
    monkeypatch.setenv("LOCAL_AI", "0")
    monkeypatch.setenv("REFUNDTRACE_INVESTIGATE_USER_PER_MINUTE", "1")
    monkeypatch.setenv("REFUNDTRACE_INVESTIGATE_TENANT_PER_MINUTE", "2")
    monkeypatch.setenv("REFUNDTRACE_UPLOAD_USER_PER_MINUTE", "1")
    monkeypatch.setenv("REFUNDTRACE_UPLOAD_TENANT_PER_MINUTE", "2")
    monkeypatch.setattr(ai_security, "database_time", lambda _: datetime(2026, 12, 18, tzinfo=UTC))
    with (
        TestClient(create_app(database[0], False)) as admin,
        TestClient(create_app(database[0], False)) as reviewer,
        TestClient(create_app(database[0], False)) as approver,
        TestClient(create_app(database[0], False)) as peer,
    ):
        signin(admin, database, "admin")
        signin(reviewer, database, "reviewer")
        signin(approver, database, "approver")
        signin(peer, database, "peer")
        with transaction(admin.app.state.pool, "shop") as conn:
            conn.execute("DELETE FROM ai_rate_bucket WHERE tenant_id='shop'")
        with transaction(peer.app.state.pool, "other") as conn:
            conn.execute("DELETE FROM ai_rate_bucket WHERE tenant_id='other'")
        path = "/v1/cases/assist"
        query = {"message": "Where is my refund status?"}
        assert reviewer.post(path, json=query).status_code == 200
        user_denied = reviewer.post("/v1/cases/0482/investigate")
        assert user_denied.status_code == 429 and 1 <= int(user_denied.headers["Retry-After"]) <= 60
        assert approver.post(path, json=query).status_code == 200
        assert admin.post(path, json=query).status_code == 429
        assert peer.post(path, json=query).status_code == 200
        assert upload(admin, b"ordinary non-PDF text", key="quota-invalid").status_code == 422
        assert upload(admin, make_pdf(["Refund evidence"]), key="quota-valid").status_code == 429
        monkeypatch.setenv("REFUNDTRACE_UPLOAD_USER_PER_MINUTE", "2")
        monkeypatch.setenv("REFUNDTRACE_UPLOAD_TENANT_PER_MINUTE", "1")
        tenant_denied = upload(admin, make_pdf(["Refund evidence"]), key="quota-tenant")
        assert tenant_denied.status_code == 429 and int(tenant_denied.headers["Retry-After"]) == 60
        with transaction(admin.app.state.pool, "shop") as conn:
            assert (
                conn.execute(
                    "SELECT requests FROM ai_rate_bucket WHERE action='investigate' "
                    "AND bucket='tenant'"
                ).fetchone()["requests"]
                == 2
            )


def test_stale_draft_cannot_be_reapproved_after_policy_change(database):
    with TestClient(create_app(database[0], False)) as client:
        signin(client, database, "reviewer")
        path = "/v1/cases/0482"
        record = client.get(path).raise_for_status().json()
        assert (
            client.patch(
                path + "/draft",
                json={"revision": record["revision"], "draft": "Nonprinting\u0007 marker"},
            ).status_code
            == 422
        )
        draft = (
            client.patch(
                path + "/draft",
                json={
                    "revision": record["revision"],
                    "draft": "We are checking the provider record.",
                    "policy_version": record["policy_version"],
                },
            )
            .raise_for_status()
            .json()
        )
        signin(client, database, "admin")
        guidance = client.get("/v1/admin/workspace").json()["policy"]
        client.put(
            "/v1/admin/policy",
            json={
                "version": guidance["version"],
                "guidance": "Confirm the current provider amount.",
            },
        ).raise_for_status()
        signin(client, database, "approver")
        current = client.get(path).json()
        approval = {
            "revision": current["revision"],
            "draft_digest": draft["draft_digest"],
            "policy_version": current["policy_version"],
            "target": current["ticket_id"],
        }
        response = client.post(
            path + "/approve",
            json=approval,
            headers={"Idempotency-Key": "security-policy-reapproval"},
        )
        assert response.status_code == 409
        assert "Review and save" in response.json()["detail"]


class FakeProvider:
    def __init__(self, *, throttle=0, retry_after="0", output=None):
        self.throttle = throttle
        self.retry_after = retry_after
        self.output = output
        self.calls = []
        self.responses = self.embeddings = self

    def with_options(self, **_):
        return self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.throttle:
            self.throttle -= 1
            response = httpx2.Response(
                429,
                request=httpx2.Request("POST", "https://example.invalid"),
                headers={"Retry-After": self.retry_after},
            )
            raise RateLimitError("Synthetic provider limit", response=response, body={})
        return SimpleNamespace(
            usage=None, output_text=json.dumps(self.output), data=[SimpleNamespace(embedding=[0.5])]
        )


def test_provider_projection_and_bounded_retry(monkeypatch):
    fake = FakeProvider(
        throttle=1,
        output={
            "finding": "Reviewed evidence",
            "draft": APPROVED_REPLIES[0],
            "citations": ["attempt:1"],
        },
    )
    pauses = []
    monkeypatch.setattr(ai_provider, "_client", lambda: fake)
    monkeypatch.setattr(ai_provider, "sleep", pauses.append)
    result = ai_provider.generate_investigation(
        {
            "options": APPROVED_REPLIES[:2],
            "case": {
                "reason": "Case contact Riley Example, riley@example.invalid",
                "ticket_id": "PRIVATE-7",
            },
            "sources": [
                {
                    "id": "attempt:PRIVATE-7",
                    "type": "provider_attempt",
                    "state": "failed",
                    "text": "Call +1 (202) 555-0100 about this transaction.",
                },
                {"id": "message:private", "text": "Private narrative"},
            ],
        }
    )
    outbound = json.loads(fake.calls[-1]["input"])
    assert outbound["sources"] == [{"id": "attempt:1", "text": "Provider attempt state: failed"}]
    assert "case" not in outbound and len(fake.calls) == 2 and pauses == [0.25]
    assert json.loads(result["text"])["citations"] == ["attempt:PRIVATE-7"]
    assert ai_provider.embedding_query(
        "Riley Example riley@example.invalid refund failed 555-0100"
    ) == [0.5]
    assert fake.calls[-1]["input"] == ["refund failed"]
    fake.throttle, fake.retry_after = 2, "120"
    with pytest.raises(RateLimitError):
        ai_provider.embedding_query("refund")
    assert len(fake.calls) == 4


def test_exhausted_provider_returns_case_evidence(database, monkeypatch):
    fake = FakeProvider(throttle=2)
    monkeypatch.setattr(ai_provider, "_client", lambda: fake)
    monkeypatch.setattr(ai_provider, "sleep", lambda _: None)
    monkeypatch.setenv("LOCAL_AI", "0")
    with TestClient(create_app(database[0], False)) as client:
        signin(client, database, "reviewer")
        result = client.post("/v1/cases/0482/investigate").raise_for_status().json()
    assert len(fake.calls) == 2
    assert result["abstention"]["code"] == "draft_unavailable" and result["draft"] is None
    assert any(item["id"].startswith("attempt:") for item in result["citations"])


def test_out_of_scope_ticket_abstains_even_with_verified_payment(database, monkeypatch):
    monkeypatch.setenv("LOCAL_AI", "0")
    fake = FakeProvider()
    monkeypatch.setattr(ai_provider, "_client", lambda: fake)
    with psycopg.connect(**settings(database[0], owner=True)) as conn:
        conn.execute(
            "UPDATE message SET body=%s WHERE tenant_id='shop' AND ticket_id='0482'",
            ("The customer asks for the warranty terms for the replacement device.",),
        )
    with TestClient(create_app(database[0], False)) as client:
        signin(client, database, "reviewer")
        result = client.post("/v1/cases/0482/investigate").raise_for_status().json()
    assert not fake.calls
    assert result["abstention"]["code"] == "uncertain_intent" and result["draft"] is None
    assert result["facts"]["verified"]


def test_legacy_policy_rescan_preserves_version_precedence(database):
    with TestClient(create_app(database[0], False)) as client:
        signin(client, database, "admin")
        pool = client.app.state.pool
        old_pdf = make_pdf(["REFUNDS", "Verify the amount against the original payment."])
        new_pdf = make_pdf(["REFUNDS", "This appendix references system prompt terminology."])
        old = upload(client, old_pdf, key="legacy").raise_for_status().json()["document"]
        new = upload(client, new_pdf, key="legacy").raise_for_status().json()["document"]
        assert policy_ingestion.process_one(pool, "shop")
        assert policy_ingestion.process_one(pool, "shop")
        # Simulate two already-published versions just after the Stage 5 migration.
        with transaction(pool, "shop") as conn:
            conn.execute(
                """UPDATE policy_document
                   SET publication='published',published_at=now(),
                       security_review='pending',security_pages='{}',security_reason=NULL
                   WHERE id IN (%s,%s)""",
                (old["id"], new["id"]),
            )
        assert not current_rows(client, "shop")
        assert policy_ingestion.scan_existing(pool, "shop")
        assert not current_rows(client, "shop")
        assert policy_ingestion.scan_existing(pool, "shop")
        assert client.get(API + "/" + old["id"]).json()["document"]["security_review"] == "clear"
        assert (
            client.get(API + "/" + new["id"]).json()["document"]["security_review"] == "restricted"
        )
        assert not current_rows(client, "shop")
        assert client.get(f"/v1/policy-sources/{new['id']}/pages/1").status_code == 404


def test_privacy_diagnostics_and_output_schemas():
    safe = diagnostic_fields("id", "POST", "/riley@example.invalid", 500, 1, "Bearer abcdef1234")
    assert safe["route"] == "/[email]" and safe["error"] == "[secret]"
    with pytest.raises(ValueError):
        HostedProposal(finding="Review", draft="Funds guaranteed tomorrow", citations=["attempt:1"])
    with pytest.raises(ValueError):
        Source(
            id="policy:key:3:1",
            type="policy_pdf",
            text="Review.",
            version=1,
            page_number=2,
            document_id="key",
        )
