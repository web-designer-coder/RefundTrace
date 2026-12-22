"""Administrator-only PDF upload, preview, and publication."""

from datetime import date
from hashlib import sha256
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from service.ai_security import consume
from service.auth import CurrentActor
from service.models import ID
from service.policy_ingestion import log_action
from service.policy_pdf import MAX_UPLOAD_BYTES
from service.policy_search import lock_corpus

router = APIRouter(prefix="/v1/admin/policy-documents", tags=["Policy documents"])
DocumentKey = Annotated[str, Query(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=48)]
Title = Annotated[str, Query(min_length=3, max_length=120)]

SUMMARY = """
SELECT d.id,d.document_key,d.title,d.version,d.effective_from,d.sha256,d.publication,
       d.ingestion,d.attempts,d.failure,d.page_count,d.unreadable_pages,d.created_at,
       d.security_review,d.security_pages,d.security_reason,
       d.published_at,d.retired_at,(current.id IS NOT NULL) AS is_current
FROM policy_document d
LEFT JOIN current_policy_documents current ON (current.tenant_id,current.id)=(d.tenant_id,d.id)
"""


def document(actor, document_id):
    row = actor.conn.execute(
        SUMMARY + "WHERE d.tenant_id=%s AND d.id=%s", (actor.tenant, document_id)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Policy document not found")
    return row


def locked_document(actor, document_id):
    row = actor.conn.execute(
        """SELECT publication,ingestion,security_review FROM policy_document
           WHERE tenant_id=%s AND id=%s FOR UPDATE""",
        (actor.tenant, document_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Policy document not found")
    return row


@router.get("")
def list_documents(
    actor: CurrentActor,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    actor.require("admin")
    total = actor.conn.execute(
        "SELECT count(*) AS total FROM policy_document WHERE tenant_id=%s", (actor.tenant,)
    ).fetchone()["total"]
    items = actor.conn.execute(
        SUMMARY + "WHERE d.tenant_id=%s ORDER BY d.created_at DESC,d.id LIMIT %s OFFSET %s",
        (actor.tenant, limit, offset),
    ).fetchall()
    return {"items": items, "total": total}


def store_upload(actor, document_key, title, effective_from, payload):
    conn = actor.conn
    checksum = sha256(payload).hexdigest()
    # Serialize version allocation for a single tenant and document family.
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
        (f"policy:{actor.tenant}:{document_key}",),
    )
    existing = conn.execute(
        """SELECT id FROM policy_document WHERE tenant_id=%s AND document_key=%s
           AND effective_from=%s AND sha256=%s""",
        (actor.tenant, document_key, effective_from, checksum),
    ).fetchone()
    if existing:
        return {"document": document(actor, existing["id"]), "duplicate": True}
    version = conn.execute(
        """SELECT coalesce(max(version),0)+1 AS version FROM policy_document
           WHERE tenant_id=%s AND document_key=%s""",
        (actor.tenant, document_key),
    ).fetchone()["version"]
    document_id = uuid4().hex
    conn.execute(
        """INSERT INTO policy_document
           (tenant_id,id,document_key,title,version,effective_from,sha256,pdf,uploaded_by)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            actor.tenant,
            document_id,
            document_key,
            title,
            version,
            effective_from,
            checksum,
            payload,
            actor.name,
        ),
    )
    log_action(conn, actor.tenant, actor.name, "policy_pdf_uploaded", document_id)
    return {"document": document(actor, document_id), "duplicate": False}


@router.post("", status_code=202)
async def upload(
    request: Request,
    actor: CurrentActor,
    document_key: DocumentKey,
    title: Title,
    effective_from: date,
):
    actor.require("admin")
    await run_in_threadpool(consume, actor, "upload")
    title = " ".join(title.split())
    if len(title) < 3:
        raise HTTPException(422, "Enter a policy title")
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/pdf":
        raise HTTPException(415, "Upload an application/pdf file")
    content_length = request.headers.get("content-length")
    if (
        content_length
        and content_length.isdecimal()
        and (len(content_length) > 12 or int(content_length) > MAX_UPLOAD_BYTES)
    ):
        raise HTTPException(413, "PDFs must be 4 MB or smaller")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "PDFs must be 4 MB or smaller")
        data.extend(chunk)
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "The file does not contain a PDF")
    return await run_in_threadpool(
        store_upload, actor, document_key, title, effective_from, bytes(data)
    )


@router.get("/{document_id}")
def preview(
    document_id: ID,
    actor: CurrentActor,
    page: Annotated[int, Query(ge=1)] = 1,
):
    actor.require("admin")
    row = document(actor, document_id)
    selected_page = None
    if row["ingestion"] in ("ready", "needs_review"):
        selected_page = actor.conn.execute(
            """SELECT page_number,extracted_text,readable FROM policy_page
               WHERE tenant_id=%s AND document_id=%s AND page_number=%s""",
            (actor.tenant, document_id, page),
        ).fetchone()
        if not selected_page:
            raise HTTPException(404, "Policy page not found")
        selected_page["headings"] = [
            item["heading"]
            for item in actor.conn.execute(
                """SELECT heading FROM policy_chunk
                   WHERE tenant_id=%s AND document_id=%s AND page_number=%s AND heading IS NOT NULL
                   GROUP BY heading ORDER BY min(position)""",
                (actor.tenant, document_id, page),
            )
        ]
    return {"document": row, "page": selected_page}


@router.post("/{document_id}/publish")
def publish(document_id: ID, actor: CurrentActor):
    actor.require("admin")
    lock_corpus(actor.conn, actor.tenant, exclusive=True)
    row = locked_document(actor, document_id)
    if row["publication"] == "published":
        return document(actor, document_id)
    if row["publication"] != "draft" or row["ingestion"] != "ready":
        raise HTTPException(409, "Publish a draft only after all pages are readable")
    if row["security_review"] != "clear":
        raise HTTPException(409, "The policy must pass its content review before publication")
    actor.conn.execute(
        """UPDATE policy_document SET publication='published',published_at=now()
           WHERE tenant_id=%s AND id=%s""",
        (actor.tenant, document_id),
    )
    log_action(actor.conn, actor.tenant, actor.name, "policy_pdf_published", document_id)
    return document(actor, document_id)


@router.post("/{document_id}/retire")
def retire(document_id: ID, actor: CurrentActor):
    actor.require("admin")
    lock_corpus(actor.conn, actor.tenant, exclusive=True)
    row = locked_document(actor, document_id)
    if row["publication"] == "retired":
        return document(actor, document_id)
    if row["publication"] != "published":
        raise HTTPException(409, "Only published versions can be retired")
    actor.conn.execute(
        """UPDATE policy_document SET publication='retired',retired_at=now()
           WHERE tenant_id=%s AND id=%s""",
        (actor.tenant, document_id),
    )
    log_action(actor.conn, actor.tenant, actor.name, "policy_pdf_retired", document_id)
    return document(actor, document_id)


@router.post("/{document_id}/reprocess", status_code=202)
def reprocess(document_id: ID, actor: CurrentActor):
    actor.require("admin")
    row = locked_document(actor, document_id)
    if row["publication"] != "draft":
        raise HTTPException(409, "Upload a new version to change a published or retired PDF")
    if row["ingestion"] not in ("queued", "processing"):
        actor.conn.execute(
            """UPDATE policy_document SET ingestion='queued',attempts=0,available_at=now(),
               failure=NULL,page_count=0,unreadable_pages='{}',security_review='pending',
               security_pages='{}',security_reason=NULL WHERE tenant_id=%s AND id=%s""",
            (actor.tenant, document_id),
        )
        log_action(actor.conn, actor.tenant, actor.name, "policy_pdf_requeued", document_id)
    return document(actor, document_id)
