from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from openai import OpenAIError

from service import local_models, policy_search
from service import workflow as w
from service.ai_assist import assist
from service.ai_provider import generate_investigation, llm_model
from service.ai_security import consume
from service.auth import COOKIE, Actor, current, digest
from service.db import scope
from service.investigation_agent import Feedback, Investigation, RunIdentity
from service.investigation_agent import sse as events_sse
from service.investigation_schema import HostedProposal
from service.models import (
    ID,
    Approval,
    AssistRequest,
    Case,
    CaseCreate,
    Draft,
    Note,
    Queue,
    Revision,
    Snapshot,
    State,
)

router = APIRouter(prefix="/v1/cases", tags=["Investigations"])
Auth = Annotated[Actor, Depends(current, scope="function")]


@router.post("/assist")
def assist_message(body: AssistRequest, a: Auth):
    """Classify a message and return policy citations. No case state is changed."""
    a.require("reviewer", "approver", "admin")
    consume(a, "investigate")
    return policy_for_message(a, body.message)


def policy_for_message(a, message, record=None, strategy="case_context"):
    scope(a.conn, a.tenant)
    policy_search.lock_corpus(a.conn, a.tenant)
    if record and w.policy_version(a, lock_guidance=False) != record["policy_version"]:
        raise HTTPException(409, "Policy changed. Refresh the case and investigate again.")
    if not policy_search.has_policy_history(a.conn, a.tenant):
        if not record:
            a.conn.commit()
        return {
            **assist(message, offline=record is not None and not local_models.enabled()),
            "policy_corpus": "demo",
        }
    version = record["policy_version"] if record else w.policy_version(a)
    result = assist(message, offline=True)
    if strategy == "ticket_lexical":
        sources, mode = policy_search.search(a.conn, a.tenant, message, mode="lexical")
    elif record:
        sources, mode = policy_search.search_for_case(a.conn, a.tenant, message, record)
    else:
        sources, mode = policy_search.search(a.conn, a.tenant, message)
    if not record:
        a.conn.commit()
    return {
        **result,
        "citations": sources,
        "guidance": sources[0]["text"] if sources else "No applicable policy passage was found.",
        "retrieval_backend": f"tenant-pg-{mode}",
        "policy_corpus": "tenant",
        "policy_version": version,
        "needs_review": result["needs_review"] or not sources,
    }


@router.post("/{case_id}/investigate")
def investigate_case(case_id: ID, request: Request):
    """Run the same read-only investigation as JSON or server-sent events."""
    with contextmanager(current)(request) as actor:
        actor.require("reviewer", "approver", "admin")
        consume(actor, "investigate")
        record = w.detail(actor, case_id)
        identity = RunIdentity(
            request.app.state.pool,
            actor.tenant,
            actor.name,
            actor.request_id,
            digest(request.cookies[COOKIE]),
        )
    run = Investigation(identity, record, policy_for_message, hosted_draft)
    events = run.events()
    if "text/event-stream" in request.headers.get("accept", ""):
        return StreamingResponse(
            events_sse(events), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )
    for event, value in events:
        if event == "result":
            return value
    raise RuntimeError("Investigation did not return a result")


@router.get("/{case_id}/investigations/{run_id}")
def read_investigation_trace(case_id: ID, run_id: ID, a: Auth):
    a.require("reviewer", "approver", "admin")
    result = a.conn.execute(
        """SELECT id,case_id,case_revision,policy_version,prompt_version,model,model_revision,
                  outcome,stop_code,trace,telemetry,created_at
           FROM investigation_run WHERE tenant_id=%s AND case_id=%s AND id=%s""",
        (a.tenant, case_id, run_id),
    ).fetchone()
    if result is None:
        raise HTTPException(404, "Investigation run not found")
    return result


@router.post("/{case_id}/investigations/{run_id}/feedback", status_code=201)
def submit_investigation_feedback(case_id: ID, run_id: ID, body: Feedback, a: Auth):
    a.require("reviewer", "approver")
    if not a.conn.execute(
        "SELECT 1 FROM investigation_run WHERE tenant_id=%s AND case_id=%s AND id=%s",
        (a.tenant, case_id, run_id),
    ).fetchone():
        raise HTTPException(404, "Investigation run not found")
    created = a.conn.execute(
        """INSERT INTO investigation_feedback(tenant_id,run_id,actor_id,action,reason)
           VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
        (a.tenant, run_id, a.name, body.action, body.reason),
    ).rowcount
    return {"recorded": True, "duplicate": not bool(created)}


def hosted_draft(payload, response):
    """Keep the optional synthetic-demo adapter compatible with existing callers."""
    try:
        generated = generate_investigation(payload)
        if not generated:
            return "skipped"
        response["llm"] = {
            "enabled": False,
            "model": generated.get("model") or llm_model(),
            "usage": generated.get("usage"),
        }
        if not generated.get("text"):
            return "rejected"
        proposal = HostedProposal.model_validate_json(generated["text"])
        citations = proposal.citations
        allowed = {source["id"] for source in response["citations"]}
        draft = proposal.draft
        if (
            draft in payload["options"]
            and set(citations) <= allowed
            and any(ref.startswith("attempt:") for ref in citations)
            and (
                draft in payload["options"][:2]
                or any(
                    item["id"] in citations
                    and item["id"].startswith("attempt:")
                    and " state failed " in item["text"]
                    for item in response["citations"]
                )
            )
        ):
            response["draft"] = draft
            response["citations"] = [src for src in response["citations"] if src["id"] in citations]
            response["llm"]["enabled"] = True
            return "used"
        return "rejected"
    except (ValueError, TypeError, KeyError, OpenAIError, OSError, RuntimeError):
        return "unavailable"


@router.get("", response_model=Queue)
def cases(
    a: Auth,
    state: State | None = None,
    q: str = Query("", max_length=64),
    mine: bool = False,
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    conditions = ["i.tenant_id=%s"]
    params = [a.tenant]
    if state:
        conditions.append("i.state=%s")
        params.append(state)
    if mine:
        conditions.append("i.assignee=%s")
        params.append(a.name)
    if q.strip():
        conditions.append(
            "position(lower(%s) in lower(i.id||' '||i.ticket_id||' '||i.order_id||' '||i.reason))>0"
        )
        params.append(q.strip().lstrip("#"))
    where = " WHERE " + " AND ".join(conditions)
    metrics = a.conn.execute(
        """SELECT count(*) AS total,
        count(*) FILTER(WHERE state IN ('review','hold','escalated')) AS needs_review,
        coalesce(sum(remaining_minor),0) AS exposure,
        count(*) FILTER(WHERE pending) AS pending_events FROM ("""
        + w.SUMMARY
        + where
        + ") filtered",
        params,
    ).fetchone()
    items = a.conn.execute(
        w.SUMMARY + where + " ORDER BY i.updated_at DESC,i.id LIMIT %s OFFSET %s",
        [*params, limit, offset],
    ).fetchall()
    return {**metrics, "items": items}


@router.post("", response_model=Case, status_code=201)
def create_case(body: CaseCreate, a: Auth):
    a.require("admin")
    return w.detail(a, w.create(a, body))


@router.get("/{case_id}", response_model=Case)
def get_case(case_id: ID, a: Auth):
    return w.detail(a, case_id)


@router.get("/{case_id}/history")
def case_history(case_id: ID, a: Auth):
    w.lock(a, case_id)
    return w.history(a, case_id)


@router.post("/{case_id}/events", status_code=202)
def submit(case_id: ID, body: Snapshot, a: Auth):
    """Local admin only. Supply a full synthetic snapshot, never a payment instruction."""
    a.require("admin")
    accepted = w.enqueue(a, case_id, body)
    return {"event_id": body.event_id, "queued": accepted}


def reviewable(a, case_id, revision):
    row = w.lock(a, case_id, revision)
    pending = a.conn.execute(
        """SELECT 1 FROM inbox WHERE tenant_id=%s AND case_id=%s
              AND processed_at IS NULL LIMIT 1""",
        (a.tenant, case_id),
    ).fetchone()
    if pending or not row["verified"] or row["state"] != "review":
        raise HTTPException(409, "The current evidence does not allow this action.")
    return row


@router.patch("/{case_id}/draft", response_model=Case)
def edit(case_id: ID, body: Draft, a: Auth):
    a.require("reviewer", "approver")
    reviewable(a, case_id, body.revision)
    policy = w.policy_version(a)
    if body.policy_version is not None and body.policy_version != policy:
        raise HTTPException(409, "Policy changed. Refresh and review the draft before saving.")
    a.conn.execute(
        """UPDATE investigation SET draft=%s,draft_policy_version=%s,revision=revision+1,
           updated_at=now() WHERE tenant_id=%s AND id=%s""",
        (body.draft, policy, a.tenant, case_id),
    )
    w.audit(a, case_id, "draft_saved", digest=digest(body.draft))
    return w.detail(a, case_id)


@router.post("/{case_id}/notes", response_model=Case, status_code=201)
def annotate(case_id: ID, body: Note, a: Auth):
    a.require("reviewer", "approver")
    row = w.lock(a, case_id, body.revision)
    if row["state"] in ("approved", "dispatching", "linked", "unknown"):
        raise HTTPException(409, "Notes are locked after approval")
    a.conn.execute(
        "INSERT INTO case_note(tenant_id,case_id,actor_id,body) VALUES (%s,%s,%s,%s)",
        (a.tenant, case_id, a.name, body.body),
    )
    a.conn.execute(
        "UPDATE investigation SET revision=revision+1,updated_at=now() WHERE tenant_id=%s AND id=%s",
        (a.tenant, case_id),
    )
    w.audit(a, case_id, "note_added")
    return w.detail(a, case_id)


@router.post("/{case_id}/actions/{action}", response_model=Case)
def action(
    case_id: ID,
    action: Literal["claim", "release", "escalate", "reopen", "reject"],
    body: Revision,
    a: Auth,
):
    a.require("reviewer", "approver")
    row = w.lock(a, case_id, body.revision)
    state = row["state"]
    owner = row["assignee"]
    draft = row["draft"]
    if state not in ("review", "hold", "escalated"):
        raise HTTPException(409, "This case is locked")
    if action in ("claim", "release"):
        if owner not in (None, a.name):
            raise HTTPException(409, "Case assigned to another operator")
        owner = a.name if action == "claim" else None
    elif action == "escalate":
        state = "escalated"
    elif action == "reopen":
        a.require("approver")
        if state != "escalated":
            raise HTTPException(409, "Only escalated cases can be reopened")
        state = "review" if row["verified"] and row["remaining_minor"] else "hold"
    elif action == "reject":
        if not draft:
            raise HTTPException(409, "No draft to reject")
        draft = None
    a.conn.execute(
        """UPDATE investigation SET state=%s,assignee=%s,draft=%s,revision=revision+1,updated_at=now()
            WHERE tenant_id=%s AND id=%s""",
        (state, owner, draft, a.tenant, case_id),
    )
    w.audit(a, case_id, action)
    return w.detail(a, case_id)


@router.post("/{case_id}/approve")
def approve(case_id: ID, body: Approval, a: Auth, idempotency_key: Annotated[ID, Header()]):
    """Record approval and one queued local action. Nothing is sent to a helpdesk."""
    a.require("approver")
    w.lock(a, case_id)
    old = a.conn.execute(
        """SELECT p.id,p.case_id,p.actor_id,p.revision,p.draft_digest,p.policy_version,
        p.target,o.status FROM approval p JOIN outbox o ON o.tenant_id=p.tenant_id AND o.approval_id=p.id
        WHERE p.tenant_id=%s AND p.request_key=%s""",
        (a.tenant, idempotency_key),
    ).fetchone()
    if old:
        if (
            old["case_id"] != case_id
            or old["actor_id"] != a.name
            or any(old[k] != v for k, v in body.model_dump().items())
        ):
            raise HTTPException(409, "Idempotency key used for a different request")
        return {"approval_id": old["id"], "status": old["status"]}
    row = reviewable(a, case_id, body.revision)
    policy = w.policy_version(a)
    if row["draft"] and row["draft_policy_version"] != policy:
        raise HTTPException(409, "Policy changed. Review and save the draft before approving.")
    if (
        not row["draft"]
        or digest(row["draft"]) != body.draft_digest
        or body.policy_version != policy
        or row["ticket_id"] != body.target
    ):
        raise HTTPException(409, "Review the exact draft, policy and destination again")
    uid = uuid4().hex
    a.conn.execute(
        """INSERT INTO approval(tenant_id,id,case_id,actor_id,revision,draft_digest,policy_version,target,request_key)
      VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            a.tenant,
            uid,
            case_id,
            a.name,
            body.revision,
            body.draft_digest,
            body.policy_version,
            body.target,
            idempotency_key,
        ),
    )
    a.conn.execute(
        "INSERT INTO outbox(tenant_id,approval_id,action_key) VALUES (%s,%s,%s)",
        (a.tenant, uid, uid),
    )
    a.conn.execute(
        "UPDATE investigation SET state='approved',updated_at=now(),revision=revision+1 WHERE tenant_id=%s AND id=%s",
        (a.tenant, case_id),
    )
    w.audit(a, case_id, "approval_queued", approval_id=uid)
    return {"approval_id": uid, "status": "queued"}
