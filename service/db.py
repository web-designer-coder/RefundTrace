"""PostgreSQL connections. Only the local bootstrap command uses the owner password."""

import os
from contextlib import contextmanager
from pathlib import Path

from dotenv import dotenv_values
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "data" / "local"
DATABASE = "refundtrace_dev"
ROLE = "refundtrace_api"


def settings(database=DATABASE, *, owner=False):
    conf = {**dotenv_values(ROOT / ".env"), **os.environ}
    return {
        "host": conf.get("REFUNDTRACE_DB_HOST", "127.0.0.1"),
        "port": int(
            conf.get("REFUNDTRACE_DB_PORT", 5432 if "REFUNDTRACE_DB_HOST" in conf else 15432)
        ),
        "dbname": database,
        "user": conf.get("REFUNDTRACE_OWNER", "refundtrace") if owner else ROLE,
        "password": conf["POSTGRES_PASSWORD"] if owner else (LOCAL / "db.key").read_text().strip(),
        "row_factory": dict_row,
        "connect_timeout": 5,
    }


def new_pool(database=DATABASE):
    return ConnectionPool(kwargs=settings(database), min_size=1, max_size=8, open=False, timeout=5)


def scope(conn, tenant):
    conn.execute("SELECT set_config('rt.tenant', %s, true)", (tenant,))


@contextmanager
def transaction(pool, tenant):
    with pool.connection() as conn:
        scope(conn, tenant)
        yield conn


def grant_access(conn):
    conn.execute(
        sql.SQL("GRANT EXECUTE ON FUNCTION redeem_reviewer(text,text,text) TO {}").format(
            sql.Identifier(ROLE)
        )
    )
    for tables, permissions in [
        ("reviewer_invitation", "SELECT,INSERT,UPDATE,DELETE"),
        ("tenant,membership,local_account", "SELECT"),
        ("admin_history", "SELECT,INSERT"),
        ("review_policy", "SELECT,INSERT,UPDATE"),
        ("policy_document", "SELECT,INSERT,UPDATE"),
        ("policy_page,policy_chunk", "SELECT,INSERT,DELETE"),
        ("policy_chunk", "UPDATE (embedding,embed_attempts,embed_after,embed_lease)"),
        ("current_policy_documents,current_policy_chunks", "SELECT"),
        ("investigation_run,investigation_feedback", "SELECT,INSERT"),
        ("ai_rate_bucket", "SELECT,INSERT,UPDATE,DELETE"),
        ("security_event", "SELECT,INSERT"),
        ("connector_event_replay", "SELECT,INSERT"),
        ("membership", "UPDATE (role,active)"),
        ("app_session", "SELECT,INSERT,DELETE"),
        ("login_limit", "SELECT,INSERT,UPDATE,DELETE"),
        (
            "audit_entry,message,approval,case_note,merchant_order,ticket,obligation",
            "SELECT,INSERT",
        ),
        ("attempt,investigation,inbox,outbox", "SELECT,INSERT,UPDATE"),
    ]:
        conn.execute(
            sql.SQL("GRANT {} ON {} TO {}").format(
                sql.SQL(permissions), sql.SQL(tables), sql.Identifier(ROLE)
            )
        )
    conn.execute(
        sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {}").format(sql.Identifier(ROLE))
    )
