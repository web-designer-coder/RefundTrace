"""Business operations. Callers supply a tenant-scoped transaction."""

from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from service.auth import digest
from service.domain import reconcile
from service.models import Snapshot
from service.policy_search import lock_corpus

POLICY = "local-v1"


def policy_version(a, *, lock_guidance=True):
    lock_corpus(a.conn, a.tenant)
    row = a.conn.execute(
        "SELECT version FROM review_policy WHERE tenant_id=%s"
        + (" FOR SHARE" if lock_guidance else ""),
        (a.tenant,),
    ).fetchone()
    guidance = row["version"] if row else POLICY
    docs = a.conn.execute(
        """SELECT d.id,d.publication,(c.id IS NOT NULL) AS current
           FROM policy_document d
           LEFT JOIN current_policy_documents c ON (c.tenant_id,c.id)=(d.tenant_id,d.id)
           WHERE d.tenant_id=%s AND d.publication<>'draft' ORDER BY d.id""",
        (a.tenant,),
    ).fetchall()
    if not docs:
        return guidance
    versions = "|".join(f"{item['id']}:{item['publication']}:{item['current']}" for item in docs)
    return "catalog-" + digest(guidance + "|" + versions)[:48]


SUMMARY = """
 SELECT i.id,i.ticket_id,i.order_id,i.obligation_id,i.assignee,i.state,i.reason,i.revision,
 i.remaining_minor,i.updated_at,i.provider_version,o.amount_minor,o.currency,m.account_id,
 EXISTS(SELECT FROM inbox b WHERE b.tenant_id=i.tenant_id AND b.case_id=i.id AND b.processed_at IS NULL) AS pending
 FROM investigation i
 JOIN obligation o ON (o.tenant_id,o.id)=(i.tenant_id,i.obligation_id)
 JOIN merchant_order m ON (m.tenant_id,m.id)=(i.tenant_id,i.order_id)
"""


def audit(a, case, action, **detail):
    a.conn.execute(
        """INSERT INTO audit_entry(tenant_id,case_id,actor_ref,action,request_id,detail)
                    VALUES (%s,%s,%s,%s,%s,%s)""",
        (a.tenant, case, a.name, action, a.request_id, Jsonb(detail)),
    )


def create(a, body, case_id=None):
    case_id = case_id or uuid4().hex
    c = a.conn
    t = a.tenant
    c.execute(
        "INSERT INTO merchant_order VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
        (t, body.order_id, body.account_id),
    )
    account = c.execute(
        "SELECT account_id FROM merchant_order WHERE tenant_id=%s AND id=%s", (t, body.order_id)
    ).fetchone()
    if account["account_id"] != body.account_id:
        raise HTTPException(409, "Order belongs to another account")
    c.execute("INSERT INTO ticket VALUES (%s,%s,%s,'closed')", (t, body.ticket_id, body.order_id))
    c.execute(
        "INSERT INTO message VALUES (%s,%s,%s,%s,'support',%s)",
        (t, uuid4().hex, body.ticket_id, body.sent_at, body.message),
    )
    c.execute(
        "INSERT INTO obligation VALUES (%s,%s,%s,%s,%s)",
        (t, body.obligation_id, body.order_id, body.amount_minor, body.currency),
    )
    c.execute(
        """INSERT INTO investigation(tenant_id,id,ticket_id,obligation_id,order_id,state,verified,reason)
        VALUES (%s,%s,%s,%s,%s,'hold',false,'Waiting for payment evidence.')""",
        (t, case_id, body.ticket_id, body.obligation_id, body.order_id),
    )
    audit(a, case_id, "case_created")
    return case_id


def lock(a, case_id, revision=None):
    cx = a.conn
    rec = cx.execute(
        """SELECT i.*,o.amount_minor,o.currency,m.account_id FROM investigation i
        JOIN obligation o ON o.id=i.obligation_id AND o.tenant_id=i.tenant_id
        JOIN merchant_order m ON m.id=i.order_id AND m.tenant_id=i.tenant_id
        WHERE i.tenant_id=%s AND i.id=%s FOR UPDATE OF i""",
        (a.tenant, case_id),
    ).fetchone()
    if not rec:
        raise HTTPException(404, "Case not found")
    if revision is not None and revision != rec["revision"]:
        raise HTTPException(409, "Case changed. Refresh before continuing.")
    return rec


def enqueue(a, case_id, event: Snapshot, connector=None):
    row = lock(a, case_id)
    if (event.account_id, event.obligation_id, event.currency) != (
        row["account_id"],
        row["obligation_id"],
        row["currency"],
    ):
        raise HTTPException(409, "Evidence does not match this case")
    body = event.model_dump(mode="json")
    connector = connector or "local:" + event.account_id
    key = (a.tenant, connector, event.event_id)
    if not a.conn.execute(
        """INSERT INTO inbox(tenant_id,connector,event_id,occurred_at,body,case_id)
        VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
        (*key, event.occurred_at, Jsonb(body), case_id),
    ).rowcount:
        existing = a.conn.execute(
            """SELECT body,case_id FROM inbox WHERE tenant_id=%s AND connector=%s AND event_id=%s""",
            key,
        ).fetchone()
        if existing["case_id"] != case_id or existing["body"] != body:
            raise HTTPException(409, "Event ID already used with different content")
        return False
    audit(a, case_id, "event_received", event_id=event.event_id)
    return True


def attempts(a, obl):
    return a.conn.execute(
        """SELECT provider_ref,connector,amount_minor,state,event_version FROM attempt
        WHERE tenant_id=%s AND obligation_id=%s ORDER BY provider_ref""",
        (a.tenant, obl),
    ).fetchall()


class ProviderReferenceConflict(ValueError):
    pass


def apply_snapshot(a, job):
    event = Snapshot.model_validate(job["body"])
    case_id = job["case_id"]
    row = lock(a, case_id)
    guarded_retry = (
        job["replay_count"] > 0
        and job["quarantine_revision"] == row["revision"]
        and row["state"] == "hold"
        and not row["verified"]
    )
    if event.version < row["provider_version"] or (
        job["replay_count"] > 0 and event.version == row["provider_version"] and not guarded_retry
    ):
        audit(a, case_id, "stale_event_ignored", event_id=event.event_id)
        return "stale"
    old = attempts(a, event.obligation_id)
    before = {p["provider_ref"]: (p["amount_minor"], p["state"]) for p in old}
    latest = {p.provider_ref: (p.amount_minor, p.state) for p in event.attempts}
    # Each verified event is a complete snapshot, never a partial delta.
    same = event.version == row["provider_version"] and not guarded_retry
    if same and row["verified"] == event.verified and (not event.verified or before == latest):
        audit(a, case_id, "equivalent_snapshot_ignored", event_id=event.event_id)
        return "stale"
    conflict = same or (
        event.verified
        and any(ref not in latest or latest[ref][0] != value[0] for ref, value in before.items())
    )
    if event.verified and not conflict:
        for p in event.attempts:
            changed = a.conn.execute(
                """INSERT INTO attempt(tenant_id,id,obligation_id,connector,provider_ref,amount_minor,state,event_version)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (tenant_id,connector,provider_ref) DO UPDATE
                SET state=excluded.state,event_version=excluded.event_version
                WHERE attempt.obligation_id=excluded.obligation_id AND attempt.amount_minor=excluded.amount_minor""",
                (
                    a.tenant,
                    uuid4().hex,
                    event.obligation_id,
                    job["connector"],
                    p.provider_ref,
                    p.amount_minor,
                    p.state,
                    event.version,
                ),
            )
            if not changed.rowcount:
                # The caller rolls back the entire work item, including earlier attempts.
                raise ProviderReferenceConflict(
                    "Provider reference already bound to another obligation"
                )
    verified = event.verified and not conflict
    result = reconcile(
        row["amount_minor"], row["currency"], attempts(a, event.obligation_id), verified
    )
    reason = "Contradictory snapshot. Verify provider records." if conflict else result.reason
    a.conn.execute(
        """UPDATE investigation SET provider_version=%s,verified=%s,state=%s,
        remaining_minor=%s,reason=%s,draft=NULL,updated_at=now(),revision=revision+1
        WHERE tenant_id=%s AND id=%s""",
        (event.version, verified, result.state, result.remaining, reason, a.tenant, case_id),
    )
    if cancel_queued(a, case_id):
        audit(a, case_id, "approval_invalidated_by_evidence", event_id=event.event_id)
    audit(
        a,
        case_id,
        "evidence_conflict" if conflict else "reconciled",
        event_id=event.event_id,
        state=result.state,
        remaining_minor=result.remaining,
    )
    return "conflict" if conflict else "applied"


def cancel_queued(a, case_id):
    return a.conn.execute(
        """UPDATE outbox o SET status='cancelled' FROM approval p
        WHERE o.tenant_id=p.tenant_id AND o.approval_id=p.id AND p.tenant_id=%s
        AND p.case_id=%s AND o.status='queued'""",
        (a.tenant, case_id),
    ).rowcount


def history(a, case_id):
    return a.conn.execute(
        """SELECT id,actor_ref,action,recorded_at,request_id,detail FROM audit_entry
     WHERE tenant_id=%s AND case_id=%s ORDER BY id""",
        (a.tenant, case_id),
    ).fetchall()


def detail(a, case_id):
    row = lock(a, case_id)
    key = (a.tenant, case_id)
    rec = a.conn.execute(SUMMARY + " WHERE i.tenant_id=%s AND i.id=%s", key).fetchone()

    def many(sql):
        return a.conn.execute(sql, key).fetchall()

    return dict(
        **rec,
        verified=row["verified"],
        draft=row["draft"],
        draft_digest=digest(row["draft"]) if row["draft"] else None,
        draft_policy_version=row["draft_policy_version"] if row["draft"] else None,
        policy_version=policy_version(a),
        policy_guidance=(
            a.conn.execute(
                "SELECT guidance FROM review_policy WHERE tenant_id=%s", (a.tenant,)
            ).fetchone()
            or {}
        ).get("guidance"),
        history=history(a, case_id),
        attempts=attempts(a, row["obligation_id"]),
        messages=a.conn.execute(
            "SELECT id,speaker,sent_at,body FROM message WHERE tenant_id=%s AND ticket_id=%s ORDER BY sent_at",
            (a.tenant, row["ticket_id"]),
        ).fetchall(),
        notes=many(
            "SELECT actor_id,body,created_at FROM case_note WHERE tenant_id=%s AND case_id=%s ORDER BY id"
        ),
        events=many(
            "SELECT event_id,occurred_at,received_at,processed_at,result,retries FROM inbox WHERE tenant_id=%s AND case_id=%s ORDER BY received_at,event_id"
        ),
        actions=many("""SELECT p.id,p.actor_id,p.revision,p.approved_at,o.status,o.remote_id FROM approval p JOIN outbox o
            ON p.id=o.approval_id AND p.tenant_id=o.tenant_id WHERE p.tenant_id=%s AND p.case_id=%s ORDER BY p.approved_at"""),
    )
