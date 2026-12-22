"""Process tenant PDF jobs without holding a database connection during extraction."""

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from service import local_models, policy_search
from service.ai_security import audit_security
from service.db import transaction

log = logging.getLogger("uvicorn.error")


def log_action(conn, tenant, actor, action, target):
    conn.execute(
        "INSERT INTO admin_history(tenant_id,actor,action,target) VALUES (%s,%s,%s,%s)",
        (tenant, actor, action, target),
    )


def claim(conn, tenant):
    for row in conn.execute(
        """UPDATE policy_document SET ingestion='failed',lease_token=NULL,lease_until=NULL,
                  failure='The worker stopped during the final attempt. Reprocess to try again.'
           WHERE tenant_id=%s AND ingestion='processing' AND lease_until<=now() AND attempts>=3
           RETURNING id""",
        (tenant,),
    ):
        log_action(conn, tenant, "worker", "policy_ingestion_failed", row["id"])
    return conn.execute(
        """WITH next_job AS (
               SELECT id FROM policy_document
               WHERE tenant_id=%s AND attempts<3 AND
                   ((ingestion='queued' AND available_at<=now())
                     OR (ingestion='processing' AND lease_until<=now()))
               ORDER BY available_at,created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED
           )
           UPDATE policy_document d SET ingestion='processing',attempts=attempts+1,
               lease_token=%s,lease_until=now()+interval '90 seconds'
           FROM next_job WHERE d.tenant_id=%s AND d.id=next_job.id
           RETURNING d.id,d.pdf,d.attempts,d.lease_token""",
        (tenant, uuid4().hex, tenant),
    ).fetchone()


def extract(payload):
    system_env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
    child = subprocess.run(
        [sys.executable, "-I", str(Path(__file__).with_name("policy_pdf.py").resolve())],
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=20,
        check=True,
        env=system_env,
    )
    return json.loads(child.stdout)


def finish(conn, tenant, job, result):
    document_id = job["id"]
    keys = (tenant, document_id)
    current = conn.execute(
        """SELECT 1 FROM policy_document WHERE tenant_id=%s AND id=%s
           AND ingestion='processing' AND lease_token=%s FOR UPDATE""",
        (*keys, job["lease_token"]),
    ).fetchone()
    if not current:
        return
    if result is None:
        final = job["attempts"] >= 3
        conn.execute(
            """UPDATE policy_document SET lease_token=NULL,lease_until=NULL,ingestion=%s,
               failure=%s,available_at=now()+%s*interval '1 second' WHERE tenant_id=%s AND id=%s""",
            (
                "failed" if final else "queued",
                "Extraction exceeded its limits or stopped unexpectedly.",
                2 ** job["attempts"],
                *keys,
            ),
        )
        if final:
            log_action(conn, tenant, "worker", "policy_ingestion_failed", document_id)
        return
    pages = result.get("pages", [])
    unreadable = [page["page_number"] for page in pages if not page["readable"]]
    failure = result.get("error")
    status = "failed" if failure else "needs_review" if unreadable else "ready"
    security_reason = result.get("security_reason") or ("invalid_pdf" if failure else None)
    flagged = result.get("security_pages", [])
    conn.execute("DELETE FROM policy_chunk WHERE tenant_id=%s AND document_id=%s", keys)
    conn.execute("DELETE FROM policy_page WHERE tenant_id=%s AND document_id=%s", keys)
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO policy_page VALUES (%s,%s,%s,%s,%s)",
            [(*keys, p["page_number"], p["extracted_text"], p["readable"]) for p in pages],
        )
        cursor.executemany(
            """INSERT INTO policy_chunk (tenant_id,document_id,page_number,position,heading,body)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            [
                (*keys, p["page_number"], index, chunk["heading"], chunk["body"])
                for p in pages
                for index, chunk in enumerate(p["chunks"], 1)
            ],
        )
    conn.execute(
        """UPDATE policy_document SET ingestion=%s,lease_token=NULL,lease_until=NULL,
           page_count=%s,unreadable_pages=%s,failure=%s,security_review=%s,
           security_pages=%s,security_reason=%s WHERE tenant_id=%s AND id=%s""",
        (
            status,
            len(pages),
            unreadable,
            failure,
            "restricted" if security_reason else "clear",
            flagged,
            security_reason,
            *keys,
        ),
    )
    log_action(conn, tenant, "worker", "policy_ingestion_" + status, document_id)
    if security_reason:
        audit_security(conn, tenant, "policy:" + document_id, "policy_security_restricted")


def process_one(pool, tenant):
    with transaction(pool, tenant) as conn:
        job = claim(conn, tenant)
    if not job:
        return False
    try:
        result = extract(job["pdf"])
    except (subprocess.SubprocessError, OSError, ValueError):
        result = None
    with transaction(pool, tenant) as conn:
        finish(conn, tenant, job, result)
    return True


def scan_existing(pool, tenant):
    with transaction(pool, tenant) as conn:
        row = conn.execute(
            """SELECT id,pdf FROM policy_document WHERE tenant_id=%s AND ingestion='ready'
               AND security_review='pending' ORDER BY created_at,id LIMIT 1""",
            (tenant,),
        ).fetchone()
    if not row:
        return False
    try:
        result = extract(row["pdf"])
        reason = result.get("security_reason") or ("invalid_pdf" if result.get("error") else None)
        flagged = result.get("security_pages", [])
    except (subprocess.SubprocessError, OSError, ValueError):
        reason, flagged = "scan_incomplete", []
    with transaction(pool, tenant) as conn:
        policy_search.lock_corpus(conn, tenant, exclusive=True)
        updated = conn.execute(
            """UPDATE policy_document SET security_review=%s,security_pages=%s,security_reason=%s
               WHERE tenant_id=%s AND id=%s AND security_review='pending' AND ingestion='ready'""",
            ("restricted" if reason else "clear", flagged, reason, tenant, row["id"]),
        )
        if updated.rowcount:
            log_action(conn, tenant, "worker", "policy_security_rescanned", row["id"])
            if reason:
                audit_security(conn, tenant, "policy:" + row["id"], "policy_security_restricted")
    return True


def run(pool, stop):
    while not stop.is_set():
        worked = False
        try:
            with pool.connection() as conn:
                tenants = conn.execute("SELECT DISTINCT tenant_id FROM local_account").fetchall()
            for tenant in tenants:
                if stop.is_set():
                    return
                extracted = process_one(pool, tenant["tenant_id"])
                rescanned = not extracted and scan_existing(pool, tenant["tenant_id"])
                indexed = (
                    not (extracted or rescanned)
                    and local_models.enabled()
                    and policy_search.index_batch(pool, tenant["tenant_id"])
                )
                worked = bool(extracted or rescanned or indexed or worked)
        except Exception as error:  # noqa: BLE001 - keep polling through database outages
            log.error("Policy worker unavailable: %s", type(error).__name__)
            stop.wait(2)
        if not worked:
            stop.wait(0.75)
