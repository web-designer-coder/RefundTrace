"""A DB-backed local worker. Each job and its effects commit together."""

import logging
import threading
from uuid import uuid4

from service.auth import Actor
from service.db import scope
from service.workflow import ProviderReferenceConflict, apply_snapshot, audit, cancel_queued, lock

log = logging.getLogger("uvicorn.error")


def process_one(conn, tenant):
    scope(conn, tenant)
    job = conn.execute(
        """SELECT * FROM inbox WHERE tenant_id=%s AND processed_at IS NULL
        AND available_at<=now() ORDER BY received_at,event_id LIMIT 1 FOR UPDATE SKIP LOCKED""",
        (tenant,),
    ).fetchone()
    if not job:
        return False
    a = Actor(tenant, "worker", "worker", conn, uuid4().hex)
    key = (tenant, job["connector"], job["event_id"])
    failure = None
    fence = None
    try:
        with conn.transaction():
            result = apply_snapshot(a, job)
    except Exception as error:  # noqa: BLE001 - malformed jobs must be retried or quarantined
        log.error("Processing failed: %s (request %s)", type(error).__name__, a.request_id)
        failure = (
            "provider_reference_conflict"
            if isinstance(error, ProviderReferenceConflict)
            else "invalid_snapshot"
            if isinstance(error, ValueError)
            else "processing_failed"
        )
        retry = job["retries"] + 1
        conn.execute(
            """UPDATE inbox SET retries=%s,available_at=now()+%s*interval '1 second',failure_code=%s
            WHERE tenant_id=%s AND connector=%s AND event_id=%s""",
            (retry, 2**retry, failure, *key),
        )
        if retry < 3 and not isinstance(error, ValueError):
            return True
        case_id = job["case_id"]
        case = lock(a, case_id)
        version = job["body"].get("version", 0)
        if type(version) is not int:
            version = 0
        if job["quarantine_revision"] == case["revision"]:
            fence = case["revision"]
        elif version >= case["provider_version"]:
            conn.execute(
                """UPDATE investigation SET state='hold',verified=false,remaining_minor=NULL,
                    draft=NULL,revision=revision+1,updated_at=now(),reason='Event could not be applied. Verify the source.',
                    provider_version=greatest(provider_version,%s)
                    WHERE tenant_id=%s AND id=%s""",
                (version, tenant, case_id),
            )
            cancel_queued(a, case_id)
            if version > case["provider_version"]:
                fence = case["revision"] + 1
        audit(
            a,
            case_id,
            "event_quarantined",
            event_id=job["event_id"],
            failure_code=failure,
            replay_count=job["replay_count"],
        )
        result = "dead"
    conn.execute(
        """UPDATE inbox SET processed_at=now(),result=%s,failure_code=%s,quarantine_revision=%s
              WHERE tenant_id=%s AND connector=%s AND event_id=%s""",
        (result, failure, fence, *key),
    )
    return True


def run(pool, stop: threading.Event):
    while not stop.is_set():
        more = False
        try:
            with pool.connection() as conn:
                tenants = conn.execute("SELECT DISTINCT tenant_id FROM local_account").fetchall()
            for tenant in tenants:
                with pool.connection() as conn:
                    more = process_one(conn, tenant["tenant_id"]) or more
        except Exception as error:  # noqa: BLE001 - keep the durable worker alive during outages
            log.error("Worker unavailable: %s", type(error).__name__)
            stop.wait(2)
        if not more:
            stop.wait(0.75)
