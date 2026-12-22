"""Run with python -m service.setup. Local database initialization only."""

import hashlib
import os
import secrets
from pathlib import Path

import psycopg
from psycopg import sql

from service.auth import Actor, hasher
from service.db import DATABASE, LOCAL, ROLE, ROOT, grant_access, settings
from service.models import CaseCreate, Snapshot
from service.worker import process_one
from service.workflow import create, enqueue

ACCOUNTS = {
    "reviewer": ("shop", "reviewer"),
    "approver": ("shop", "approver"),
    "admin": ("shop", "admin"),
    "peer": ("other", "reviewer"),
    "partner_admin": ("other", "admin"),
}
MIGRATIONS = [
    "db/schema.sql",
    "db/002_workspace.sql",
    "db/003_stream.sql",
    "db/004_controls.sql",
    "db/005_policy_documents.sql",
    "db/006_policy_search.sql",
    "db/007_investigation_runs.sql",
    "db/008_ai_security.sql",
    "db/009_investigation_telemetry.sql",
    "db/010_connector_replay.sql",
    "db/011_reviewer_invitations.sql",
]


def record_snapshot(conn, actor, tenant, case_id, case, attempts, version, at, verified=True):
    enqueue(
        actor,
        case_id,
        Snapshot(
            event_id=f"evt_{case_id}_{version}",
            version=version,
            occurred_at=at,
            account_id=case.account_id,
            obligation_id=case.obligation_id,
            currency="INR",
            verified=verified,
            attempts=attempts if verified else [],
        ),
    )
    process_one(conn, tenant)


def migrate(conn):
    conn.execute("SELECT pg_advisory_xact_lock(4800201)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS rt_migration (name text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz DEFAULT now())"
    )
    for filename in MIGRATIONS:
        source = (ROOT / filename).read_text(encoding="utf8")
        checksum = hashlib.sha256(source.encode()).hexdigest()
        row = conn.execute(
            "SELECT checksum FROM rt_migration WHERE name=%s", (filename,)
        ).fetchone()
        if row:
            if row["checksum"] != checksum:
                raise RuntimeError(f"Changed migration: {filename}. Add a new migration instead.")
            continue
        if filename == "db/schema.sql":
            # The original standalone DDL has its own transaction wrapper.
            source = source.split("BEGIN;", 1)[1].rsplit("COMMIT;", 1)[0]
        conn.execute(source)
        conn.execute("INSERT INTO rt_migration(name,checksum) VALUES (%s,%s)", (filename, checksum))
    grant_access(conn)


def seed(conn, credentials):
    for user, (tenant, role) in ACCOUNTS.items():
        conn.execute("INSERT INTO tenant VALUES (%s) ON CONFLICT DO NOTHING", (tenant,))
        if conn.execute("SELECT 1 FROM local_account WHERE username=%s", (user,)).fetchone():
            continue
        conn.execute(
            "INSERT INTO membership(tenant_id,actor_id,role) VALUES (%s,%s,%s)",
            (tenant, user, role),
        )
        conn.execute(
            "INSERT INTO local_account(username,tenant_id,actor_id,password_hash) VALUES (%s,%s,%s,%s)",
            (user, tenant, user, hasher.hash(credentials[user])),
        )
    for tenant, id, amount, replacement in [
        ("shop", "0482", 240000, 0),
        ("shop", "0479", 89900, None),
        ("shop", "0475", 129000, 129000),
        ("shop", "0471", 240000, 90000),
        ("other", "1001", 32000, 0),
    ]:
        if conn.execute(
            "SELECT 1 FROM investigation WHERE tenant_id=%s AND id=%s", (tenant, id)
        ).fetchone():
            continue
        a = Actor(tenant, "setup", "admin", conn, "seed-" + id)
        case = CaseCreate(
            order_id="ORD-8231" if id == "0482" else "ORD-" + id,
            ticket_id=id,
            account_id="acct_11" if tenant == "shop" else "acct_22",
            obligation_id="obl_" + id,
            currency="INR",
            amount_minor=amount,
            sent_at="2026-12-01T09:18:00Z",
            message=f"Your ₹{amount // 100:,} refund went through.",
        )
        create(a, case, id)
        attempts = [{"provider_ref": "first_" + id, "amount_minor": amount, "state": "succeeded"}]

        record_snapshot(conn, a, tenant, id, case, attempts, 1, "2026-12-01T09:12:00Z")
        attempts[0]["state"] = "failed"
        record_snapshot(conn, a, tenant, id, case, attempts, 2, "2026-12-02T14:06:00Z")
        if replacement:
            attempts.append(
                {"provider_ref": "second_" + id, "amount_minor": replacement, "state": "succeeded"}
            )
            record_snapshot(conn, a, tenant, id, case, attempts, 3, "2026-12-02T15:01:00Z")
        elif replacement is None:
            record_snapshot(conn, a, tenant, id, case, attempts, 3, "2026-12-02T15:01:00Z", False)


def setup():
    LOCAL.mkdir(parents=True, exist_ok=True)
    webhook_key = LOCAL / "stripe_test.secret"
    if not webhook_key.exists():
        webhook_key.write_text(secrets.token_hex(32), encoding="ascii")
    key = LOCAL / "db.key"
    accounts = Path(os.getenv("REFUNDTRACE_ACCOUNTS", LOCAL / "accounts.txt"))
    with psycopg.connect(**settings(DATABASE, owner=True)) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (ROLE,)).fetchone()
        if exists and not key.exists():
            raise RuntimeError("Runtime role exists. Restore its local db.key before continuing.")
        if not key.exists():
            key.write_text(secrets.token_hex(32), encoding="ascii")
        if not exists:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {}"
                ).format(sql.Identifier(ROLE), sql.Literal(key.read_text().strip()))
            )
        migrate(conn)
        if not accounts.exists():
            if conn.execute("SELECT 1 FROM local_account LIMIT 1").fetchone():
                raise RuntimeError(
                    "Existing accounts detected. Restore the local credentials file."
                )
            accounts.write_text(
                "".join(f"{name} {secrets.token_urlsafe(18)}\n" for name in ACCOUNTS),
                encoding="ascii",
            )
        credentials = dict(line.split() for line in accounts.read_text().splitlines())
        new_accounts = ACCOUNTS.keys() - credentials.keys()
        if new_accounts:
            for name in sorted(new_accounts):
                if conn.execute(
                    "SELECT 1 FROM local_account WHERE username=%s", (name,)
                ).fetchone():
                    raise RuntimeError("Existing account missing from the local credentials file.")
                credentials[name] = secrets.token_urlsafe(18)
            temp = accounts.with_suffix(".new")
            temp.write_text(
                "".join(f"{name} {password}\n" for name, password in credentials.items()),
                encoding="ascii",
            )
            temp.replace(accounts)
        seed(conn, credentials)
    with psycopg.connect(**settings()) as conn:
        assert conn.execute("SELECT count(*) AS n FROM investigation").fetchone()["n"] == 0
    print(f"Database ready. Sign-ins stored in {accounts}")


if __name__ == "__main__":
    setup()
