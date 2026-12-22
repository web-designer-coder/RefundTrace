"""Tenant controls. Administrators cannot change their own privileges."""

import os
import secrets
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import Field

from service.api.integrations import stripe_routes
from service.auth import CurrentActor, digest
from service.connectors import zendesk
from service.models import ID, Input, Invite
from service.workflow import POLICY, audit

router = APIRouter(prefix="/v1/admin", tags=["Workspace administration"])
Connector = Annotated[str, Query(pattern=r"^(stripe|local:[A-Za-z0-9_-]{1,64})$")]
EVENT_COLUMNS = """connector,event_id,case_id,received_at,occurred_at,processed_at,
    result,retries,failure_code,replay_count,available_at,body->>'version' AS provider_version"""


class Member(Input):
    role: Literal["reviewer", "approver", "admin"]
    active: bool


class Guidance(Input):
    version: ID
    guidance: str = Field(min_length=3, max_length=1500)


def log(a, action, target):
    a.conn.execute(
        "INSERT INTO admin_history(tenant_id,actor,action,target) VALUES (%s,%s,%s,%s)",
        (a.tenant, a.name, action, target),
    )


@router.get("/workspace")
def workspace(a: CurrentActor):
    a.require("admin")
    return {
        "members": a.conn.execute(
            "SELECT actor_id,role,active FROM membership WHERE tenant_id=%s ORDER BY actor_id",
            (a.tenant,),
        ).fetchall(),
        "policy": a.conn.execute(
            "SELECT version,guidance FROM review_policy WHERE tenant_id=%s", (a.tenant,)
        ).fetchone()
        or {"version": POLICY, "guidance": ""},
        "history": a.conn.execute(
            "SELECT actor,action,target,recorded_at FROM admin_history WHERE tenant_id=%s ORDER BY id DESC LIMIT 100",
            (a.tenant,),
        ).fetchall(),
        "security_events": a.conn.execute(
            """SELECT category,recorded_at FROM security_event
               WHERE tenant_id=%s ORDER BY recorded_at DESC LIMIT 20""",
            (a.tenant,),
        ).fetchall(),
        "connectors": {
            "stripe_configured": a.tenant in stripe_routes(),
            "zendesk_configured": bool(zendesk.settings())
            and a.tenant == os.getenv("ZENDESK_TENANT", "shop"),
            **a.conn.execute(
                "SELECT count(*) FILTER(WHERE processed_at IS NULL) AS pending,count(*) FILTER(WHERE result='dead') AS quarantined,max(received_at) AS last_event FROM inbox WHERE tenant_id=%s",
                (a.tenant,),
            ).fetchone(),
        },
    }


@router.get("/investigation-metrics")
def investigation_metrics(a: CurrentActor, hours: int = Query(24, ge=1, le=168)):
    a.require("admin")
    recent = """SELECT outcome,stop_code,telemetry,trace FROM investigation_run
                WHERE tenant_id=%s AND created_at>=now()-make_interval(hours=>%s)
                AND telemetry<>'{}'::jsonb"""
    args = (a.tenant, hours)
    totals = a.conn.execute(
        f"""WITH runs AS ({recent})
            SELECT count(*) AS runs,
                count(*) FILTER (WHERE outcome='abstained') AS abstentions,
                count(*) FILTER (WHERE jsonb_array_length(telemetry->'fallbacks')>0) AS fallbacks,
                coalesce(sum((telemetry->>'model_calls')::int),0) AS model_calls,
                coalesce(sum((telemetry->>'input_tokens')::int),0) AS input_tokens,
                coalesce(sum((telemetry->>'output_tokens')::int),0) AS output_tokens,
                count(*) FILTER (WHERE telemetry->>'cost_basis'='hosted_estimate') AS priced_hosted_runs,
                count(*) FILTER (WHERE telemetry->>'cost_basis'='hosted_unpriced') AS unpriced_hosted_runs,
                sum((telemetry->>'estimated_hosted_cost_usd')::numeric)::float AS estimated_hosted_cost_usd,
                percentile_disc(0.95) WITHIN GROUP (ORDER BY (telemetry->>'elapsed_ms')::float)
                    AS p95_elapsed_ms,
                percentile_disc(0.95) WITHIN GROUP (ORDER BY (telemetry->>'first_evidence_ms')::float)
                    AS p95_first_evidence_ms
            FROM runs""",
        args,
    ).fetchone()
    breakdown = a.conn.execute(
        f"""WITH runs AS ({recent})
            SELECT telemetry->>'route' AS route,telemetry->>'retrieval_backend' AS retrieval,
                   stop_code,count(*) AS runs
            FROM runs GROUP BY 1,2,3 ORDER BY 1,2,3""",
        args,
    ).fetchall()
    steps = a.conn.execute(
        f"""WITH runs AS ({recent})
            SELECT item->>'step' AS step,item->>'status' AS status,count(*) AS observations,
                   percentile_disc(0.95) WITHIN GROUP (ORDER BY (item->>'elapsed_ms')::float)
                       AS p95_ms
            FROM runs CROSS JOIN LATERAL jsonb_array_elements(trace) AS t(item)
            WHERE item->>'status' IN ('done','stopped') GROUP BY 1,2 ORDER BY 1,2""",
        args,
    ).fetchall()
    return {"hours": hours, **totals, "breakdown": breakdown, "steps": steps}


@router.get("/connector-events")
def connector_events(
    a: CurrentActor,
    status: Literal["all", "failed", "pending"] = "failed",
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0),
):
    a.require("admin")
    predicate = {
        "all": "TRUE",
        "failed": "(result IN ('dead','conflict') OR failure_code IS NOT NULL)",
        "pending": "processed_at IS NULL",
    }[status]
    items = a.conn.execute(
        f"""SELECT {EVENT_COLUMNS} FROM inbox WHERE tenant_id=%s AND {predicate}
            ORDER BY received_at DESC,connector,event_id LIMIT %s OFFSET %s""",
        (a.tenant, limit + 1, offset),
    ).fetchall()
    health = a.conn.execute(
        """SELECT connector,count(*) FILTER (WHERE processed_at IS NULL) AS pending,
                  count(*) FILTER (WHERE result='dead') AS quarantined,
                  count(*) FILTER (WHERE result='conflict') AS conflicts,
                  max(received_at) AS last_received,
                  max(processed_at) FILTER (WHERE result='applied') AS last_applied
           FROM inbox WHERE tenant_id=%s GROUP BY connector ORDER BY connector""",
        (a.tenant,),
    ).fetchall()
    return {"items": items[:limit], "has_more": len(items) > limit, "health": health}


@router.get("/connector-events/{event_id}")
def connector_event(event_id: ID, connector: Connector, a: CurrentActor):
    a.require("admin")
    record = a.conn.execute(
        f"""SELECT {EVENT_COLUMNS} FROM inbox
            WHERE tenant_id=%s AND connector=%s AND event_id=%s""",
        (a.tenant, connector, event_id),
    ).fetchone()
    if not record:
        raise HTTPException(404, "Connector event not found")
    return record


@router.post("/connector-events/{event_id}/replay", status_code=202)
def replay_connector_event(
    event_id: ID, connector: Connector, a: CurrentActor, idempotency_key: Annotated[ID, Header()]
):
    a.require("admin")
    identity = (a.tenant, connector, event_id)
    row = a.conn.execute(
        """SELECT case_id,result,replay_count FROM inbox
           WHERE tenant_id=%s AND connector=%s AND event_id=%s FOR UPDATE""",
        identity,
    ).fetchone()
    if not row:
        raise HTTPException(404, "Connector event not found")
    previous = a.conn.execute(
        """SELECT replay_number FROM connector_event_replay
           WHERE tenant_id=%s AND connector=%s AND event_id=%s AND replay_key=%s""",
        (*identity, idempotency_key),
    ).fetchone()
    if previous:
        return {**previous, "duplicate": True}
    if row["result"] != "dead":
        raise HTTPException(409, "Only a quarantined event can be replayed")
    number = row["replay_count"] + 1
    a.conn.execute(
        """INSERT INTO connector_event_replay
           (tenant_id,connector,event_id,replay_key,replay_number) VALUES (%s,%s,%s,%s,%s)""",
        (*identity, idempotency_key, number),
    )
    a.conn.execute(
        """UPDATE inbox SET processed_at=NULL,result=NULL,retries=0,available_at=now(),replay_count=%s
           WHERE tenant_id=%s AND connector=%s AND event_id=%s""",
        (number, *identity),
    )
    audit(a, row["case_id"], "event_replay_queued", event_id=event_id, replay_number=number)
    return {"replay_number": number, "duplicate": False}


@router.post("/invitations", status_code=201)
def invite(body: Invite, a: CurrentActor):
    a.require("admin")
    name = body.username.lower()
    if a.conn.execute("SELECT 1 FROM local_account WHERE username=%s", (name,)).fetchone():
        raise HTTPException(409, "Username unavailable. Choose a different username.")
    code = secrets.token_urlsafe(24)
    row = a.conn.execute(
        """INSERT INTO reviewer_invitation(tenant_id, username, issued_by, code_hash, expires_at)
           VALUES (%s,%s,%s,%s,now()+interval '24 hours')
           ON CONFLICT (tenant_id, username) DO UPDATE SET issued_by=excluded.issued_by,
             code_hash=excluded.code_hash, expires_at=excluded.expires_at RETURNING expires_at""",
        (a.tenant, name, a.name, digest(code)),
    ).fetchone()
    log(a, "reviewer_invited", name)
    return {"username": name, "code": code, "expires_at": row["expires_at"]}


@router.delete("/invitations/{username}", status_code=204)
def revoke_invite(username: ID, a: CurrentActor):
    a.require("admin")
    if not a.conn.execute(
        "DELETE FROM reviewer_invitation WHERE tenant_id=%s AND username=%s",
        (a.tenant, username.lower()),
    ).rowcount:
        raise HTTPException(404, "No pending invitation for that username.")
    log(a, "invitation_revoked", username.lower())


@router.put("/members/{actor_id}")
def update_member(actor_id: ID, body: Member, a: CurrentActor):
    a.require("admin")
    if actor_id == a.name:
        raise HTTPException(403, "Another administrator must change your membership")
    if not a.conn.execute(
        "UPDATE membership SET role=%s,active=%s WHERE tenant_id=%s AND actor_id=%s",
        (body.role, body.active, a.tenant, actor_id),
    ).rowcount:
        raise HTTPException(404, "Unknown member")
    if not body.active or body.role != "admin":
        a.conn.execute(
            "DELETE FROM reviewer_invitation WHERE tenant_id=%s AND issued_by=%s",
            (a.tenant, actor_id),
        )
    a.conn.execute(
        "DELETE FROM app_session WHERE username IN (SELECT username FROM local_account WHERE tenant_id=%s AND actor_id=%s)",
        (a.tenant, actor_id),
    )
    log(a, "role_" + body.role + ("_active" if body.active else "_suspended"), actor_id)
    return body


@router.put("/policy")
def publish(body: Guidance, a: CurrentActor):
    a.require("admin")
    version = "policy-" + uuid4().hex
    if not body.guidance.strip():
        raise HTTPException(422, "Guidance required")
    if body.version == POLICY:
        result = a.conn.execute(
            "INSERT INTO review_policy VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (a.tenant, version, body.guidance),
        )
    else:
        result = a.conn.execute(
            "UPDATE review_policy SET version=%s,guidance=%s WHERE tenant_id=%s AND version=%s",
            (version, body.guidance, a.tenant, body.version),
        )
    if not result.rowcount:
        raise HTTPException(409, "Reload the current policy before editing")
    log(a, "published", version)
    return {"version": version, "guidance": body.guidance}
