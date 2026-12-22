"""Local signed-provider ingress and change stream for the review workspace."""

import asyncio
import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from typing import Annotated

from dotenv import dotenv_values
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from requests.exceptions import RequestException
from starlette.concurrency import run_in_threadpool

from service.auth import COOKIE, Actor, current, digest
from service.connectors import zendesk
from service.connectors.stripe import snapshot as stripe_snapshot
from service.db import ROOT, scope
from service.models import ID, Snapshot
from service.workflow import audit, enqueue, lock, policy_version

router = APIRouter(prefix="/v1", tags=["Local integrations"])
CurrentActor = Annotated[Actor, Depends(current, scope="function")]
CONNECTOR = "stripe_test"


def stripe_routes():
    raw = os.getenv("STRIPE_TEST_ROUTES") or ENV.get("STRIPE_TEST_ROUTES")
    if raw:
        routes = json.loads(raw)
    else:
        routes = {
            os.getenv("STRIPE_TENANT", "shop"): {
                "secret": os.getenv("STRIPE_WEBHOOK_SECRET") or ENV.get("STRIPE_WEBHOOK_SECRET"),
                "key": os.getenv("STRIPE_SECRET_KEY") or ENV.get("STRIPE_SECRET_KEY"),
            }
        }
    valid = {
        tenant: r
        for tenant, r in routes.items()
        if r.get("secret") and (r.get("key") or "").startswith("sk_test_")
    }
    if any(len({r[k] for r in valid.values()}) != len(valid) for k in ("key", "secret")):
        raise HTTPException(503, "Stripe tenants require distinct test credentials")
    return valid


SECRET_FILE = Path(__file__).resolve().parents[2] / "data" / "local" / "stripe_test.secret"
ENV = dotenv_values(ROOT / ".env")


def verify_signature(raw: bytes, header: str, secret: str, now: int | None = None):
    parts = {}
    for item in header.split(","):
        key, sep, value = item.partition("=")
        if sep and key in ("t", "v1"):
            parts.setdefault(key, []).append(value)
    try:
        timestamp = int(parts["t"][0])
    except (KeyError, ValueError, IndexError):
        return False
    current_time = int(time.time()) if now is None else now
    if abs(current_time - timestamp) > 300:
        return False
    signed = str(timestamp).encode() + b"." + raw
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in parts.get("v1", []))


@router.post("/webhooks/stripe-test", status_code=202)
async def stripe_test(request: Request, stripe_signature: str = Header(default="")):
    raw = await request.body()
    if len(raw) > 65536:
        raise HTTPException(413, "Webhook payload too large")
    secret = SECRET_FILE.read_text(encoding="ascii").strip()
    if not verify_signature(raw, stripe_signature, secret):
        raise HTTPException(400, "Invalid webhook signature")
    try:
        envelope = json.loads(raw)
        if not isinstance(envelope, dict) or envelope.get("type") != "refund_snapshot.updated":
            raise ValueError("Unsupported event type")
        event = Snapshot.model_validate(envelope["data"]["object"])
    except (ValueError, KeyError, TypeError, ValidationError):
        raise HTTPException(422, "Unsupported synthetic refund snapshot") from None
    return await run_in_threadpool(
        accept_snapshot,
        request.app.state.pool,
        os.getenv("SIMULATOR_TENANT", "shop"),
        event,
        request.state.request_id,
        CONNECTOR,
    )


def accept_snapshot(pool, tenant, event, request_id, connector="stripe"):
    with pool.connection() as conn:
        scope(conn, tenant)
        row = conn.execute(
            "SELECT id FROM investigation WHERE tenant_id=%s AND obligation_id=%s",
            (tenant, event.obligation_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Obligation not found")
        actor = Actor(tenant, "stripe_test", "admin", conn, request_id)
        if (
            connector == "stripe"
            and conn.execute(
                "SELECT 1 FROM inbox WHERE tenant_id=%s AND connector=%s AND event_id=%s",
                (tenant, connector, event.event_id),
            ).fetchone()
        ):
            return {"event_id": event.event_id, "queued": False}
        accepted = enqueue(actor, row["id"], event, connector)
    return {"event_id": event.event_id, "queued": accepted}


@router.post("/webhooks/stripe", status_code=202)
async def stripe_live_test_mode(request: Request, stripe_signature: str = Header(default="")):
    """Accept genuine Stripe test-mode refund events and verify them with Stripe's SDK."""
    routes = stripe_routes()
    if not routes:
        raise HTTPException(503, "Configure Stripe test credentials")
    raw = await request.body()
    if len(raw) > 65536:
        raise HTTPException(413, "Webhook payload too large")
    for tenant, route in routes.items():
        if verify_signature(raw, stripe_signature, route["secret"]):
            event = await run_in_threadpool(
                stripe_snapshot,
                {"raw": raw, "signature": stripe_signature},
                route["secret"],
                route["key"],
            )
            return await run_in_threadpool(
                accept_snapshot, request.app.state.pool, tenant, event, request.state.request_id
            )
    raise HTTPException(400, "Invalid webhook signature")


@router.get("/stream")
def stream(
    request: Request,
    actor: CurrentActor,
    after: int | None = None,
    once: bool = False,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
):
    if last_event_id is not None:
        try:
            after = int(last_event_id)
        except ValueError:
            raise HTTPException(422, "Invalid event cursor") from None
    if after is None:
        after = actor.conn.execute(
            "SELECT coalesce(max(id),0) AS cursor FROM audit_entry WHERE tenant_id=%s",
            (actor.tenant,),
        ).fetchone()["cursor"]
    if not 0 <= after <= 2**63 - 1:
        raise HTTPException(422, "Invalid stream cursor")

    token_hash = digest(request.cookies[COOKIE])
    tenant, name = actor.tenant, actor.name

    def poll(cursor):
        # The opening request releases its connection before the first yield.
        with request.app.state.pool.connection() as conn:
            scope(conn, tenant)
            valid = conn.execute(
                """SELECT 1 FROM app_session s JOIN local_account l USING(username)
                JOIN membership m USING(tenant_id,actor_id)
                WHERE s.token_hash=%s AND s.expires_at>now() AND l.enabled
                AND l.tenant_id=%s AND l.actor_id=%s""",
                (token_hash, tenant, name),
            ).fetchone()
            if not valid:
                return None
            return conn.execute(
                """SELECT a.id,a.case_id,i.revision FROM audit_entry a
                JOIN investigation i ON i.tenant_id=a.tenant_id AND i.id=a.case_id
                WHERE a.tenant_id=%s AND a.id>%s ORDER BY a.id LIMIT 100""",
                (tenant, cursor),
            ).fetchall()

    async def generate():
        cursor = after
        while True:
            rows = await run_in_threadpool(poll, cursor)
            if rows is None:
                return
            for row in rows:
                cursor = row["id"]
                payload = json.dumps({"case_id": row["case_id"], "revision": row["revision"]})
                yield f"id: {cursor}\nevent: case_update\ndata: {payload}\n\n"
            if not rows:
                yield ": keepalive\n\n"
            if once:
                return
            await asyncio.sleep(1)

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/simulator/helpdesk/dispatch")
def dispatch_helpdesk(actor: CurrentActor, case_id: ID | None = None):
    """Complete one queued approval inside the clearly labelled local helpdesk simulator."""
    actor.require("admin")
    row = actor.conn.execute(
        """SELECT o.approval_id,p.case_id,p.target,p.revision,p.draft_digest,p.policy_version FROM outbox o
        JOIN approval p ON p.tenant_id=o.tenant_id AND p.id=o.approval_id
        JOIN investigation i ON i.tenant_id=p.tenant_id AND i.id=p.case_id
        WHERE o.tenant_id=%s AND o.status='queued' AND (%s::text IS NULL OR p.case_id=%s)
        ORDER BY EXISTS(SELECT FROM inbox b WHERE b.tenant_id=i.tenant_id AND b.case_id=i.id AND b.processed_at IS NULL),
        p.approved_at,p.id LIMIT 1 FOR UPDATE OF i SKIP LOCKED""",
        (actor.tenant, case_id, case_id),
    ).fetchone()
    if not row:
        return {"status": "empty"}
    case_id = row["case_id"]
    case = lock(actor, case_id)
    keys = (actor.tenant, row["approval_id"])
    if not actor.conn.execute(
        "SELECT 1 FROM outbox WHERE tenant_id=%s AND approval_id=%s AND status='queued' FOR UPDATE",
        keys,
    ).fetchone():
        return {"status": "empty"}
    if actor.conn.execute(
        "SELECT 1 FROM inbox WHERE tenant_id=%s AND case_id=%s AND processed_at IS NULL",
        (actor.tenant, case_id),
    ).fetchone():
        return {"status": "deferred", "case_id": case_id}
    if (
        case["state"] != "approved"
        or not case["verified"]
        or case["revision"] != row["revision"] + 1
        or case["ticket_id"] != row["target"]
        or not case["draft"]
        or digest(case["draft"]) != row["draft_digest"]
        or row["policy_version"] != policy_version(actor)
    ):
        actor.conn.execute(
            "UPDATE outbox SET status='cancelled' WHERE tenant_id=%s AND approval_id=%s", keys
        )
        actor.conn.execute(
            "UPDATE investigation SET state='review',draft=NULL,revision=revision+1,updated_at=now() WHERE tenant_id=%s AND id=%s AND state='approved' AND revision=%s",
            (actor.tenant, case_id, row["revision"] + 1),
        )
        audit(actor, case_id, "approval_invalidated", approval_id=row["approval_id"])
        return {"status": "cancelled", "case_id": case_id}
    if zendesk.settings() and actor.tenant != os.getenv("ZENDESK_TENANT", "shop"):
        raise HTTPException(403, "No helpdesk for this workspace")
    if zendesk.settings():
        actor.conn.execute(
            "UPDATE outbox SET status='sending' WHERE tenant_id=%s AND approval_id=%s",
            (actor.tenant, row["approval_id"]),
        )
        actor.conn.commit()
        try:
            remote_id = zendesk.send_followup(
                row["approval_id"],
                row["target"],
                f"Refund review for ticket {row['target']}",
                case["draft"],
            )
        except (RequestException, ValueError, KeyError, TypeError):
            scope(actor.conn, actor.tenant)
            actor.conn.execute(
                "UPDATE outbox SET status='unknown' WHERE tenant_id=%s AND approval_id=%s",
                (actor.tenant, row["approval_id"]),
            )
            audit(actor, case_id, "helpdesk_result_unknown", approval_id=row["approval_id"])
            actor.conn.commit()
            raise HTTPException(
                502, "Zendesk result is unknown. Reconcile before retrying."
            ) from None
        scope(actor.conn, actor.tenant)
        lock(actor, case_id)
        simulated = False
    else:
        remote_id = "sim-helpdesk-" + row["approval_id"][:12]
        simulated = True
    actor.conn.execute(
        """UPDATE outbox SET status='sent',remote_id=%s
        WHERE tenant_id=%s AND approval_id=%s AND status=%s""",
        (remote_id, actor.tenant, row["approval_id"], "queued" if simulated else "sending"),
    )
    actor.conn.execute(
        "UPDATE investigation SET state='linked',revision=revision+1,updated_at=now() WHERE tenant_id=%s AND id=%s AND state='approved'",
        (actor.tenant, case_id),
    )
    audit(
        actor,
        case_id,
        "helpdesk_simulated" if simulated else "helpdesk_sent",
        approval_id=row["approval_id"],
        remote_id=remote_id,
    )
    return {"status": "sent", "remote_id": remote_id, "case_id": case_id, "simulated": simulated}


@router.post("/helpdesk/reconcile/{approval_id}")
def reconcile_helpdesk(approval_id: str, actor: CurrentActor):
    actor.require("admin")
    if not zendesk.settings() or actor.tenant != os.getenv("ZENDESK_TENANT", "shop"):
        raise HTTPException(503, "Zendesk credentials are not configured")
    row = actor.conn.execute(
        "SELECT case_id,status FROM outbox JOIN approval ON approval.id=outbox.approval_id AND approval.tenant_id=outbox.tenant_id WHERE outbox.tenant_id=%s AND outbox.approval_id=%s",
        (actor.tenant, approval_id),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Approval not found")
    if row["status"] not in ("unknown", "sending"):
        return {"status": row["status"], "reconciled": False}
    remote_id = zendesk.find_followup(approval_id)
    if not remote_id:
        return {"status": row["status"], "reconciled": False}
    lock(actor, row["case_id"])
    updated = actor.conn.execute(
        "UPDATE outbox SET status='sent',remote_id=%s WHERE tenant_id=%s AND approval_id=%s AND status IN ('sending','unknown')",
        (remote_id, actor.tenant, approval_id),
    )
    if not updated.rowcount:
        return {"status": "sent", "reconciled": False}
    actor.conn.execute(
        "UPDATE investigation SET state='linked',revision=revision+1,updated_at=now() WHERE tenant_id=%s AND id=%s AND state='approved'",
        (actor.tenant, row["case_id"]),
    )
    audit(
        actor, row["case_id"], "helpdesk_reconciled", approval_id=approval_id, remote_id=remote_id
    )
    return {"status": "sent", "remote_id": remote_id, "reconciled": True}


def catch_up(pool, tenant, key, since):
    import logging
    from uuid import uuid4

    from service.connectors.stripe import from_event, recent_events

    for raw in recent_events(key, since):
        with pool.connection() as conn:
            scope(conn, tenant)
            if conn.execute(
                "SELECT 1 FROM inbox WHERE tenant_id=%s AND connector='stripe' AND event_id=%s",
                (tenant, raw["id"]),
            ).fetchone():
                continue
        try:
            accept_snapshot(pool, tenant, from_event(raw, key), uuid4().hex)
        except HTTPException as error:
            if error.status_code >= 500:
                raise
            logging.getLogger("uvicorn.error").warning(
                "Stripe reconciliation skipped event (%s)", error.status_code
            )


def reconcile_periodically(pool, stop):
    import logging

    while not stop.is_set():
        for tenant, route in stripe_routes().items():
            if stop.is_set():
                return
            try:
                catch_up(pool, tenant, route["key"], int(time.time()) - 86400)
            except Exception as exc:  # noqa: BLE001 - isolate failures per provider account
                logging.getLogger("uvicorn.error").error(
                    "Stripe reconciliation failed (%s)", type(exc).__name__
                )
        stop.wait(300)
