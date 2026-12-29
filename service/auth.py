"""Local accounts and revocable, cookie-based sessions for the development workspace."""

import hashlib
import os
import secrets
from dataclasses import dataclass
from typing import Annotated
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from service.db import scope
from service.models import Login, Signup

router = APIRouter(prefix="/v1/auth", tags=["Session"])


def session_cookie(origin):
    # Browsers share cookies across localhost ports. Keep each demo session separate.
    port = urlsplit(origin).port
    return "rt_session" if port in (None, 3310) else f"rt_session_{port}"


COOKIE = session_cookie(os.getenv("REFUNDTRACE_ORIGIN", ""))
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_hex(24))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@dataclass
class Actor:
    tenant: str
    name: str
    role: str
    conn: object
    request_id: str

    def require(self, *roles):
        if self.role not in roles:
            raise HTTPException(403, "Insufficient permissions")


def identify(conn, username):
    account = conn.execute(
        "SELECT tenant_id,actor_id FROM local_account WHERE enabled AND username=%s", (username,)
    ).fetchone()
    if not account:
        raise HTTPException(401, "Sign in again")
    tenant = account["tenant_id"]
    scope(conn, tenant)
    member = conn.execute(
        "SELECT role FROM membership WHERE active AND tenant_id=%s AND actor_id=%s",
        (tenant, account["actor_id"]),
    ).fetchone()
    if not member:
        raise HTTPException(403, "Membership required")
    return tenant, account["actor_id"], member["role"]


def current(request: Request):
    token = request.cookies.get(COOKIE, "")
    if not token:
        raise HTTPException(401, "Sign in to continue")
    expected = request.headers.get("x-workspace-session")
    if expected is not None and not secrets.compare_digest(
        expected.encode(), digest("csrf:" + token).encode()
    ):
        raise HTTPException(401, "Workspace session changed")
    if request.method not in ("GET", "HEAD") and not secrets.compare_digest(
        request.headers.get("x-csrf-token", "").encode(), digest("csrf:" + token).encode()
    ):
        raise HTTPException(403, "Refresh your session before making changes")
    with request.app.state.pool.connection() as conn:
        session = conn.execute(
            "SELECT username FROM app_session WHERE token_hash=%s AND expires_at>now()",
            (digest(token),),
        ).fetchone()
        if not session:
            raise HTTPException(401, "Sign in again")
        yield Actor(*identify(conn, session["username"]), conn, request.state.request_id)


CurrentActor = Annotated[Actor, Depends(current, scope="function")]


def info(tenant, actor, role, token):
    return {"tenant": tenant, "actor": actor, "role": role, "csrf": digest("csrf:" + token)}


def limit_attempts(conn, buckets):
    conn.execute("DELETE FROM login_limit WHERE until_at <= now()")
    for name, limit in buckets:
        count = conn.execute(
            """INSERT INTO login_limit VALUES (%s,1,now()+interval '5 minutes')
               ON CONFLICT (bucket) DO UPDATE SET attempts=login_limit.attempts+1
               RETURNING attempts""",
            (digest(name),),
        ).fetchone()["attempts"]
        if count > limit:
            raise HTTPException(
                429, "Too many attempts. Try again in five minutes.", headers={"Retry-After": "300"}
            )


@router.post("/signup", status_code=201)
def signup(payload: Signup, request: Request):
    if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
        raise HTTPException(415, "Use JSON")
    username = payload.username.lower()
    with request.app.state.pool.connection() as conn:
        limit_attempts(conn, [("signup:" + request.client.host, 20)])
        conn.commit()
        accepted = conn.execute(
            "SELECT redeem_reviewer(%s,%s,%s) AS accepted",
            (
                username,
                payload.code.get_secret_value(),
                hasher.hash(payload.password.get_secret_value()),
            ),
        ).fetchone()["accepted"]
        if not accepted:
            raise HTTPException(
                400, "Check the username and invitation code, or ask for a new invitation."
            )
    return {"username": username}


@router.post("/login")
def login(payload: Login, request: Request, response: Response):
    if request.headers.get("content-type", "").split(";")[0].lower() != "application/json":
        raise HTTPException(415, "Use JSON")
    username = payload.username.lower()
    with request.app.state.pool.connection() as conn:
        limit_attempts(conn, [(username, 8), ("ip:" + request.client.host, 40)])
        account = conn.execute(
            "SELECT password_hash FROM local_account WHERE enabled AND username=%s", (username,)
        ).fetchone()
        try:
            valid = hasher.verify(
                account["password_hash"] if account else dummy_hash,
                payload.password.get_secret_value(),
            )
        except VerifyMismatchError:
            valid = False
        if not valid or not account:
            # Keep the rate counter despite the HTTP error.
            conn.commit()
            raise HTTPException(401, "Invalid username or password")
        tenant, actor, role = identify(conn, username)
        conn.execute(
            "DELETE FROM login_limit WHERE bucket IN (%s,%s)",
            (digest(username), digest("ip:" + request.client.host)),
        )
        token = secrets.token_urlsafe(32)
        conn.execute(
            "DELETE FROM app_session WHERE expires_at<=now() OR token_hash=%s",
            (digest(request.cookies.get(COOKIE, "")),),
        )
        conn.execute(
            "INSERT INTO app_session VALUES (%s,%s,now()+interval '8 hours')",
            (digest(token), username),
        )
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https"
        or os.getenv("REFUNDTRACE_ORIGIN", "").startswith("https://"),
        max_age=28800,
        path="/",
    )
    return info(tenant, actor, role, token)


@router.get("/me")
def me(request: Request, actor: CurrentActor):
    return info(actor.tenant, actor.name, actor.role, request.cookies[COOKIE])


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, actor: CurrentActor):
    actor.conn.execute(
        "DELETE FROM app_session WHERE token_hash=%s", (digest(request.cookies[COOKIE]),)
    )
    response.delete_cookie(COOKIE, path="/")
