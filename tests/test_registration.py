"""Regression checks for the invitation and session lifecycle using disposable Postgres."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_postgres import database_fixture, signin

from service.api.app import create_app
from service.auth import digest, session_cookie
from service.db import transaction


@pytest.fixture(scope="module")
def cluster():
    yield from database_fixture()


@pytest.fixture
def client(cluster):
    with TestClient(create_app(cluster[0], False)) as c:
        yield c


URL = "/v1/admin/invitations"
SIGNUP = "/v1/auth/signup"


def issue(c, username):
    r = c.post(URL, json={"username": username})
    assert r.status_code == 201
    return {"username": username, "code": r.json()["code"], "password": uuid4().hex}


def test_invite_authorization_and_validation(client, cluster):
    c = client
    assert c.post(URL, json={"username": "new"}).status_code == 401
    signin(c, cluster, "reviewer")
    assert c.post(URL, json={"username": "new"}).status_code == 403
    signin(c, cluster, "admin")
    assert c.post(URL, json={"username": "ADMIN"}).status_code == 409
    assert (
        c.post(URL, json={"username": "new"}, headers={"X-CSRF-Token": "wrong"}).status_code == 403
    )
    form = issue(c, "New_user")
    with transaction(c.app.state.pool, "shop") as conn:
        row = conn.execute(
            "SELECT code_hash FROM reviewer_invitation WHERE username='new_user'"
        ).fetchone()
        assert row["code_hash"] == digest(form["code"])
    with transaction(c.app.state.pool, "other") as conn:
        assert not conn.execute(
            "SELECT * FROM reviewer_invitation WHERE username='new_user'"
        ).fetchone()
    signin(c, cluster, "partner_admin")
    assert c.delete(URL + "/new_user").status_code == 404
    c.cookies.clear()
    for changes in [
        {"role": "admin"},
        {"tenant": "other"},
        {"password": "short"},
        {"password": " " * 20},
    ]:
        result = c.post(SIGNUP, json=form | changes)
        assert result.status_code == 422 and form["code"] not in result.text
    assert c.post(SIGNUP, json=form | {"username": "wrong_user"}).status_code == 400
    assert (
        c.post(SIGNUP, json=form, headers={"Origin": "https://invalid.example"}).status_code == 403
    )
    assert c.post(SIGNUP, json=form).status_code == 201
    assert c.post(SIGNUP, json=form).status_code == 400
    assert c.get("/v1/auth/me").status_code == 401
    result = c.post("/v1/auth/login", json={k: form[k] for k in ("username", "password")}).json()
    assert (result["actor"], result["tenant"], result["role"]) == ("new_user", "shop", "reviewer")
    assert c.get("/v1/cases/1001").status_code == 404
    assert c.get("/v1/admin/workspace").status_code == 403
    assert c.get("/v1/cases", headers={"X-Workspace-Session": "stale"}).status_code == 401
    assert c.get("/v1/cases", headers={"X-Workspace-Session": result["csrf"]}).status_code == 200
    signin(c, cluster, "admin")
    audit = c.get("/v1/admin/workspace").json()["history"]
    assert {"reviewer_invited", "reviewer_joined"} <= {x["action"] for x in audit}
    assert form["code"] not in str(audit) and form["password"] not in str(audit)


def test_expiry_rotation_revocation_and_race(client, cluster):
    c = client
    signin(c, cluster, "partner_admin")
    replaced = issue(c, "new_peer")
    revoked = issue(c, "new_peer")
    assert c.post(SIGNUP, json=replaced).status_code == 400
    assert c.delete(URL + "/new_peer").status_code == 204
    assert c.post(SIGNUP, json=revoked).status_code == 400
    expired = issue(c, "new_peer")
    with transaction(c.app.state.pool, "other") as conn:
        conn.execute("UPDATE reviewer_invitation SET expires_at=now() WHERE username='new_peer'")
    assert c.post(SIGNUP, json=expired).status_code == 400
    form = issue(c, "new_peer")
    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(lambda _: c.post(SIGNUP, json=form).status_code, range(2)))
    assert sorted(statuses) == [201, 400]
    assert (
        c.post(
            "/v1/auth/login", json={"username": "new_peer", "password": form["password"]}
        ).json()["tenant"]
        == "other"
    )
    assert c.get("/v1/cases/0482").status_code == 404


def test_registration_rate_limit(client):
    with transaction(client.app.state.pool, "shop") as conn:
        conn.execute(
            """INSERT INTO login_limit VALUES (%s,20,now()+interval '1 minute')
                        ON CONFLICT(bucket) DO UPDATE SET attempts=20""",
            (digest("signup:testclient"),),
        )
    result = client.post(
        SIGNUP, json={"username": "rate", "password": uuid4().hex, "code": uuid4().hex}
    )
    assert result.status_code == 429 and int(result.headers["Retry-After"]) > 0


def test_parallel_demo_cookie_names():
    assert session_cookie("http://127.0.0.1:3310") != session_cookie("http://127.0.0.1:3395")
