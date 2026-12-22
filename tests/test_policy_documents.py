"""Exercise the policy lifecycle using real PDFs, PostgreSQL, worker and API."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from io import BytesIO
from subprocess import TimeoutExpired

import psycopg
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from test_postgres import database_fixture, signin

from service import local_models, policy_ingestion, policy_search
from service.api.app import create_app
from service.db import settings, transaction

API = "/v1/admin/policy-documents"
TODAY = datetime.now(UTC).date()


def make_pdf(*pages):
    writer = PdfWriter()
    for lines in pages:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {
                        NameObject("/F1"): DictionaryObject(
                            {
                                NameObject("/Type"): NameObject("/Font"),
                                NameObject("/Subtype"): NameObject("/Type1"),
                                NameObject("/BaseFont"): NameObject("/Helvetica"),
                            }
                        )
                    }
                )
            }
        )
        if lines:
            text = " Tj 0 -20 Td ".join(f"({line})" for line in lines)
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 13 Tf 72 720 Td {text} Tj ET".encode("ascii"))
            page[NameObject("/Contents")] = stream
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def upload(client, pdf, *, key="refund-guide", effective_from=TODAY):
    return client.post(
        API,
        content=pdf,
        headers={"Content-Type": "application/pdf"},
        params={
            "document_key": key,
            "title": "Refund guide",
            "effective_from": effective_from.isoformat(),
        },
    )


def current_rows(client, tenant):
    with transaction(client.app.state.pool, tenant) as conn:
        return conn.execute(
            "SELECT document_id,tenant_id,page_number,heading,body FROM current_policy_chunks "
            "ORDER BY page_number,position"
        ).fetchall()


@pytest.fixture(scope="module")
def policy_cluster():
    yield from database_fixture()


def test_publish_and_retire_tenant_policy_versions(policy_cluster):
    database, _ = policy_cluster
    with psycopg.connect(**settings(database, owner=True)) as owner:
        owner.execute(
            "UPDATE membership SET role='admin' WHERE tenant_id='other' AND actor_id='peer'"
        )
    pdf = make_pdf(
        ["REFUND EVIDENCE", "Verify the original amount before approving."],
        ["SETTLEMENT", "Wait for provider confirmation before sending a draft."],
    )
    app = create_app(database, start_worker=False)
    with TestClient(app) as shop, TestClient(app) as other:
        assert shop.get(API).status_code == 401
        signin(shop, policy_cluster, "reviewer")
        assert upload(shop, pdf).status_code == 403
        signin(shop, policy_cluster, "admin")
        signin(other, policy_cluster, "peer")
        assert upload(shop, b"plain text").status_code == 422
        assert upload(shop, b"%PDF-" + b"x" * (4 * 1024 * 1024)).status_code == 413
        created = upload(shop, pdf)
        assert created.status_code == 202
        original = created.json()["document"]
        assert original["ingestion"] == "queued"
        path = API + "/" + original["id"]
        duplicate = upload(shop, pdf).json()
        assert duplicate["duplicate"] and duplicate["document"]["id"] == original["id"]
        assert shop.get(API).json()["total"] == 1
        assert shop.post(path + "/publish").status_code == 409
        assert other.get(path).status_code == 404
        assert other.post(path + "/publish").status_code == 404
        assert other.get(API).json()["total"] == 0
        other_pdf = make_pdf(["SETTLEMENT", "Same day confirmation uses a second reviewer."])
        other_record = upload(other, other_pdf).raise_for_status().json()["document"]
        assert policy_ingestion.process_one(app.state.pool, "other")
        other_path = API + "/" + other_record["id"]
        assert other.post(other_path + "/publish").raise_for_status().json()["is_current"]
        assert shop.get(other_path).status_code == 404
        assert policy_ingestion.process_one(app.state.pool, "shop")
        assert not current_rows(shop, "shop")
        preview = shop.get(path + "?page=2").raise_for_status().json()
        assert preview["document"]["page_count"] == 2
        assert preview["page"]["headings"] == ["SETTLEMENT"]
        assert "Wait for provider confirmation" in preview["page"]["extracted_text"]
        assert shop.get(path + "?page=3").status_code == 404
        assert shop.post(path + "/publish").raise_for_status().json()["is_current"]
        assert shop.post(path + "/reprocess").status_code == 409
        assert {row["document_id"] for row in current_rows(shop, "shop")} == {original["id"]}
        assert {row["document_id"] for row in current_rows(other, "other")} == {other_record["id"]}
        with app.state.pool.connection() as conn:
            assert conn.execute("SELECT * FROM current_policy_chunks").fetchall() == []

        next_pdf = make_pdf(["UPDATED CHECKS", "Match the amount and the processor reference."])
        future = upload(shop, next_pdf, effective_from=TODAY + timedelta(days=5)).json()["document"]
        assert policy_ingestion.process_one(app.state.pool, "shop")
        future_path = API + "/" + future["id"]
        assert not shop.post(future_path + "/publish").raise_for_status().json()["is_current"]
        assert (
            shop.post(future_path + "/retire").raise_for_status().json()["publication"] == "retired"
        )
        assert shop.get(path).json()["document"]["is_current"]
        replacement = upload(shop, next_pdf).json()["document"]
        assert replacement["version"] == 3
        assert policy_ingestion.process_one(app.state.pool, "shop")
        replacement_path = API + "/" + replacement["id"]
        assert shop.post(replacement_path + "/publish").raise_for_status().json()["is_current"]
        assert not shop.get(path).json()["document"]["is_current"]
        assert (
            shop.post(replacement_path + "/retire").raise_for_status().json()["publication"]
            == "retired"
        )
        assert current_rows(shop, "shop") == []
        assert shop.post(replacement_path + "/publish").status_code == 409
        actions = {row["action"] for row in shop.get("/v1/admin/workspace").json()["history"]}
        assert {
            "policy_pdf_uploaded",
            "policy_ingestion_ready",
            "policy_pdf_published",
            "policy_pdf_retired",
        } <= actions


def test_retry_unreadable_pages_and_manual_reprocess(policy_cluster, monkeypatch):
    with TestClient(create_app(policy_cluster[0], start_worker=False)) as client:
        signin(client, policy_cluster, "admin")
        pdf = make_pdf(["REFUNDS", "Reviewed with the provider evidence."], [])
        record = upload(client, pdf, key="scanned-guide").raise_for_status().json()["document"]
        path = API + "/" + record["id"]

        def timeout(_):
            raise TimeoutExpired("policy_pdf", 20)

        pool = client.app.state.pool
        with monkeypatch.context() as patch:
            patch.setattr(policy_ingestion, "extract", timeout)
            for attempt in range(1, 4):
                assert policy_ingestion.process_one(pool, "shop")
                row = client.get(path).json()["document"]
                assert row["attempts"] == attempt
                assert row["ingestion"] == ("failed" if attempt == 3 else "queued")
                if attempt < 3:
                    assert not policy_ingestion.process_one(pool, "shop")
                    with transaction(pool, "shop") as conn:
                        conn.execute(
                            "UPDATE policy_document SET available_at=now() WHERE id=%s",
                            (record["id"],),
                        )
        assert client.get(path).json()["document"]["failure"]
        assert client.post(path + "/reprocess").json()["attempts"] == 0
        assert policy_ingestion.process_one(pool, "shop")
        result = client.get(path + "?page=2").raise_for_status().json()
        assert result["document"]["ingestion"] == "needs_review"
        assert result["document"]["unreadable_pages"] == [2]
        assert result["page"]["readable"] is False
        assert client.post(path + "/publish").status_code == 409
        assert not current_rows(client, "shop")


def test_expired_policy_job_lease_can_be_reclaimed(policy_cluster):
    pdf = make_pdf(["REFUND RULE", "Confirm the case amount before issuing a reply."])
    with TestClient(create_app(policy_cluster[0], start_worker=False)) as client:
        signin(client, policy_cluster, "admin")
        created = upload(client, pdf, key="lease-recovery").raise_for_status().json()["document"]
        pool = client.app.state.pool
        with transaction(pool, "shop") as conn:
            expired = policy_ingestion.claim(conn, "shop")
            assert expired["id"] == created["id"]
        assert not policy_ingestion.process_one(pool, "shop")
        with transaction(pool, "shop") as conn:
            conn.execute(
                "UPDATE policy_document SET lease_until=now()-interval '1 second' WHERE id=%s",
                (created["id"],),
            )
        assert policy_ingestion.process_one(pool, "shop")
        with transaction(pool, "shop") as conn:
            policy_ingestion.finish(conn, "shop", expired, {"error": "Stale worker result"})
        result = client.get(API + "/" + created["id"]).raise_for_status().json()["document"]
        assert result["ingestion"] == "ready"
        assert result["attempts"] == 2
        assert result["failure"] is None


def test_investigation_policy_sources_and_approval_invalidation(monkeypatch):
    monkeypatch.setenv("LOCAL_AI", "0")
    with contextmanager(database_fixture)() as cluster:
        database, _ = cluster
        with psycopg.connect(**settings(database, owner=True)) as conn:
            conn.execute(
                "UPDATE membership SET role='admin' WHERE tenant_id='other' AND actor_id='peer'"
            )
        app = create_app(database, start_worker=False)
        with (
            TestClient(app) as admin,
            TestClient(app) as other,
            TestClient(app) as reviewer,
            TestClient(app) as approver,
        ):
            signin(admin, cluster, "admin")
            signin(other, cluster, "peer")
            signin(reviewer, cluster, "reviewer")
            signin(approver, cluster, "approver")
            shop_pdf = make_pdf(
                ["REFUND EVIDENCE", "Verify a failed refund and match the amount."],
                ["REFUND APPROVAL", "Record the shop ledger before reviewing a refund."],
            )
            other_pdf = make_pdf(
                ["REFUND EVIDENCE", "Use the partner ledger for every refund review."]
            )
            shop_record = upload(admin, shop_pdf).raise_for_status().json()["document"]
            other_record = upload(other, other_pdf).raise_for_status().json()["document"]
            assert policy_ingestion.process_one(app.state.pool, "shop")
            assert policy_ingestion.process_one(app.state.pool, "other")
            shop_path = API + "/" + shop_record["id"]
            other_path = API + "/" + other_record["id"]
            assert admin.post(shop_path + "/publish").status_code == 200
            assert other.post(other_path + "/publish").status_code == 200
            future = upload(admin, other_pdf, effective_from=TODAY + timedelta(days=3)).json()[
                "document"
            ]
            assert policy_ingestion.process_one(app.state.pool, "shop")
            assert admin.post(API + "/" + future["id"] + "/publish").status_code == 200
            assert reviewer.get(f"/v1/policy-sources/{future['id']}/pages/1").status_code == 404
            monkeypatch.setattr(
                local_models, "encode_batch", lambda texts: [[1.0] + [0.0] * 383 for _ in texts]
            )
            assert policy_search.index_batch(app.state.pool, "shop") == 2
            assert policy_search.index_batch(app.state.pool, "other") == 1
            with transaction(app.state.pool, "shop") as conn:
                query_vector = policy_search.vector_value([1.0] + [0.0] * 383)
                for mode in ("lexical", "hybrid", "vector", "bm25"):
                    found, used = policy_search.search(
                        conn, "shop", "refund review", mode=mode, embedding=query_vector
                    )
                    assert used == mode
                    assert {item["document_id"] for item in found} == {shop_record["id"]}
            path = "/v1/cases/0482"
            investigation = reviewer.post(path + "/investigate", json={}).raise_for_status().json()
            pdf_sources = [
                item for item in investigation["citations"] if item.get("type") == "policy_pdf"
            ]
            assert pdf_sources and investigation["policy_corpus"] == "tenant"
            assert all(item["document_id"] == shop_record["id"] for item in pdf_sources)
            source = pdf_sources[0]
            url = f"/v1/policy-sources/{source['document_id']}/pages/{source['page_number']}"
            assert source["text"] in reviewer.get(url).raise_for_status().json()["extracted_text"]
            assert other.get(url).status_code == 404
            query = {"message": "What evidence is needed for a refund review?"}
            assert {
                item["document_id"]
                for item in other.post("/v1/cases/assist", json=query).json()["citations"]
            } == {other_record["id"]}
            irrelevant = reviewer.post(
                "/v1/cases/assist", json={"message": "stellar parallax quasar"}
            )
            assert irrelevant.json()["citations"] == [] and irrelevant.json()["needs_review"]

            before = reviewer.get(path).raise_for_status().json()
            saved = (
                reviewer.patch(
                    path + "/draft",
                    json={
                        "revision": before["revision"],
                        "draft": "We are reviewing the refund record.",
                    },
                )
                .raise_for_status()
                .json()
            )
            approval = {k: saved[k] for k in ("revision", "draft_digest", "policy_version")}
            approval["target"] = saved["ticket_id"]
            assert (
                approver.post(
                    path + "/approve", json=approval, headers={"Idempotency-Key": "stage3-policy"}
                ).status_code
                == 200
            )
            assert admin.post(shop_path + "/retire").status_code == 200
            assert reviewer.get(url).status_code == 404
            assert admin.post("/v1/simulator/helpdesk/dispatch").json()["status"] == "cancelled"
            next_run = reviewer.post(path + "/investigate", json={}).raise_for_status().json()
            assert next_run["plan"][-1] == "escalate_for_policy"
            assert next_run["draft"] is None
