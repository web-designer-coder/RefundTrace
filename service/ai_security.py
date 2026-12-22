"""Transactional AI quotas and metadata-only security audit events."""

import math
import os
from hashlib import sha256

from fastapi import HTTPException

from service.db import scope

DEFAULTS = {"upload": (12, 40), "investigate": (30, 120)}


def audit_security(conn, tenant, key, category):
    conn.execute(
        """INSERT INTO security_event(tenant_id,key,category) VALUES (%s,%s,%s)
           ON CONFLICT DO NOTHING""",
        (tenant, key, category),
    )


def limits_for(action):
    user, tenant = DEFAULTS[action]
    stem = f"REFUNDTRACE_{action.upper()}"
    return tuple(
        max(1, int(os.getenv(f"{stem}_{name}_PER_MINUTE", fallback)))
        for name, fallback in (("USER", user), ("TENANT", tenant))
    )


def database_time(conn):
    return conn.execute("SELECT clock_timestamp() AS value").fetchone()["value"]


def consume(actor, action):
    """Consume from both tiers or neither. Keep the counter if later work fails."""
    conn = actor.conn
    tenant = actor.tenant
    limits = limits_for(action)
    user_key = "user-" + sha256(actor.name.encode()).hexdigest()
    buckets = (user_key, "tenant")
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (f"quota:{tenant}:{action}",)
    )
    now = database_time(conn)
    start = now.replace(second=0, microsecond=0)
    conn.execute(
        "DELETE FROM ai_rate_bucket WHERE tenant_id=%s AND action=%s AND window_start<%s",
        (tenant, action, start),
    )
    counts = {
        row["bucket"]: row["requests"]
        for row in conn.execute(
            """SELECT bucket,requests FROM ai_rate_bucket
               WHERE tenant_id=%s AND action=%s AND window_start=%s AND bucket IN (%s,%s)""",
            (tenant, action, start, *buckets),
        )
    }
    if any(counts.get(bucket, 0) >= limit for bucket, limit in zip(buckets, limits, strict=True)):
        audit_security(
            conn, tenant, f"quota:{action}:{start.isoformat()}", f"{action}_rate_limited"
        )
        conn.commit()
        delay = max(1, math.ceil(60 - (now - start).total_seconds()))
        raise HTTPException(
            429, "Request limit reached. Try again shortly.", headers={"Retry-After": str(delay)}
        )
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO ai_rate_bucket VALUES (%s,%s,%s,%s,1)
               ON CONFLICT (tenant_id,action,bucket,window_start)
               DO UPDATE SET requests=ai_rate_bucket.requests+1""",
            [(tenant, action, bucket, start) for bucket in buckets],
        )
    conn.commit()
    scope(conn, tenant)
