"""Verify the isolated Compose release. --drill interrupts only the release DB."""

import argparse
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from statistics import median
from uuid import uuid4

import requests
from dotenv import dotenv_values

from service.auth import session_cookie

ROOT = Path(__file__).resolve().parents[1]
env = ROOT / ".release.env"
compose = ["docker", "compose", "--env-file", str(env), "-f", "compose.release.yaml"]
port = os.getenv("RELEASE_PORT") or dotenv_values(env).get("RELEASE_PORT", "3310")
origin = f"http://127.0.0.1:{port}"
base = origin + "/api/v1"


def run(*args, data=None):
    return subprocess.run(
        [*compose, *args], cwd=ROOT, input=data, stdout=subprocess.PIPE, check=True, timeout=120
    ).stdout


def db(*args, data=None):
    return run("exec", "-T", "db", *args, data=data)


def verify():
    for route, marker in [("/", "PAYMENT TRACE"), ("/workspace", "Sign in to review cases")]:
        page = requests.get(origin + route, timeout=10)
        page.raise_for_status()
        assert marker in page.text and "Explode the evidence" not in page.text
        assert page.headers["X-Frame-Options"] == "DENY"
    assert requests.get(base + "/cases", timeout=10).status_code == 401
    assert (
        requests.post(
            base + "/auth/login", headers={"Origin": "https://invalid.example"}, timeout=10
        ).status_code
        == 403
    )
    lines = (
        run("run", "--rm", "--no-deps", "-T", "migrate", "cat", "/app/accounts/accounts.txt")
        .decode()
        .splitlines()
    )
    password = dict(line.split() for line in lines)["reviewer"]
    with requests.Session() as client:
        client.headers["Origin"] = origin
        login = client.post(
            base + "/auth/login", json={"username": "reviewer", "password": password}, timeout=10
        )
        login.raise_for_status()
        client.headers["X-CSRF-Token"] = login.json()["csrf"]
        try:
            assert client.get(base + "/cases", timeout=10).json()["total"] >= 4
            assert client.get(base + "/cases/1001", timeout=10).status_code == 404
            result = client.post(base + "/cases/0482/investigate", json={}, timeout=15).json()
            assert result["human_review_required"] and result["citations"]
            assert (
                "event: case_update"
                in client.get(base + "/stream?after=0&once=true", timeout=10).text
            )
            cookies = client.cookies.get_dict()
            # Keep more live subscribers than the eight pool slots.
            with ExitStack() as stack:
                for _ in range(10):
                    stream = stack.enter_context(
                        requests.get(base + "/stream", cookies=cookies, stream=True, timeout=12)
                    )
                    stream.raise_for_status()
                    assert next(stream.iter_lines(chunk_size=1)) == b": keepalive"
                client.get(base + "/cases", timeout=10).raise_for_status()
            print("Queue remained available with ten simultaneous live subscriptions")

            def measure(_):
                start = time.perf_counter()
                res = requests.get(base + "/cases", cookies=cookies, timeout=10)
                res.raise_for_status()
                assert res.headers.get("X-Request-ID")
                return (time.perf_counter() - start) * 1000

            count = max(40, min(int(os.getenv("QUEUE_REQUESTS", "40")), 5000))
            with ThreadPoolExecutor(4) as pool:
                times = sorted(pool.map(measure, range(count)))
            print(
                f"Queue {count} requests, concurrency 4, median {median(times):.1f} ms, p95 {times[(95 * count + 99) // 100 - 1]:.1f} ms"
            )
        finally:
            client.post(base + "/auth/logout", timeout=10).raise_for_status()
        assert client.get(base + "/auth/me", timeout=10).status_code == 401
    print("Release UI, proxy, session, isolation, investigation and event stream passed")


def drill():
    source = "refundtrace_dev"
    target = "restore_" + uuid4().hex
    query = "SELECT count(*),sum(revision),(SELECT count(*) FROM audit_entry) FROM investigation"

    def fingerprint(name):
        return db("psql", "-U", "refundtrace", "-d", name, "-Atc", query)

    before = fingerprint(source)
    backup = db("pg_dump", "-U", "refundtrace", "-Fc", source)
    db("createdb", "-U", "refundtrace", target)
    try:
        db("pg_restore", "-U", "refundtrace", "--exit-on-error", "-d", target, data=backup)
        assert fingerprint(target) == before
        print(
            "Restored dump in disposable database and matched case count, revisions and audit count"
        )
    finally:
        db("dropdb", "-U", "refundtrace", target)
    try:
        run("stop", "db")
        probe = {session_cookie(origin): "offline-probe"}
        offline = requests.get(base + "/cases", cookies=probe, timeout=15)
        assert offline.status_code == 503, offline.status_code
        assert requests.get(base + "/preview/0482", timeout=10).json()["synthetic"]
    finally:
        run("start", "db")
    for _ in range(30):
        if requests.get(base + "/cases", cookies=probe, timeout=12).status_code == 401:
            break
        time.sleep(1)
    else:
        raise RuntimeError("Database connection did not recover")
    assert fingerprint(source) == before
    print("Outage returned 503, preview survived, database reconnected and data persisted")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--drill", action="store_true")
    args = parser.parse_args()
    verify()
    if args.drill:
        drill()
        verify()
