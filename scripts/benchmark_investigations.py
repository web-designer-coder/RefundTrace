"""Measure authenticated investigation SSE through the loopback Docker proxy."""

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

import requests

from scripts.release_check import base, origin, run


def percentile(values):
    ordered = sorted(values)
    return round(ordered[ceil(0.95 * len(ordered)) - 1], 1) if ordered else None


def measure(cookies, headers, case):
    started = perf_counter()
    first = None
    result = None
    event = ""
    with requests.post(
        base + f"/cases/{case}/investigate",
        cookies=cookies,
        headers=headers,
        stream=True,
        timeout=(5, 20),
    ) as response:
        status = response.status_code
        if response.ok:
            for frame in response.iter_lines(chunk_size=1):
                if frame.startswith(b"event: "):
                    event = frame[7:]
                if not frame.startswith(b"data: "):
                    continue
                data = json.loads(frame[6:])
                if (
                    event == b"progress"
                    and data["step"] == "get_case_evidence"
                    and data["status"] == "done"
                    and first is None
                ):
                    first = (perf_counter() - started) * 1000
                if event in (b"result", b"error"):
                    if event == b"result":
                        result = data
                    break
    elapsed = (perf_counter() - started) * 1000
    return status, first, elapsed, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, choices=range(1, 25), default=12, metavar="1–24")
    parser.add_argument("--concurrency", type=int, choices=range(1, 9), default=4, metavar="1–8")
    parser.add_argument("--max-p95-ms", type=float, default=12000)
    parser.add_argument("--max-first-ms", type=float, default=1500)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    password = dict(
        line.split()
        for line in run(
            "run", "--rm", "--no-deps", "-T", "migrate", "cat", "/app/accounts/accounts.txt"
        )
        .decode()
        .splitlines()
    )["reviewer"]
    with requests.Session() as client:
        client.headers["Origin"] = origin
        login = client.post(
            base + "/auth/login", json={"username": "reviewer", "password": password}, timeout=10
        )
        login.raise_for_status()
        client.headers["X-CSRF-Token"] = login.json()["csrf"]
        try:
            cookies = client.cookies.get_dict()
            headers = {**client.headers, "Accept": "text/event-stream"}
            with ThreadPoolExecutor(args.concurrency) as pool:
                times = list(
                    pool.map(lambda _: measure(cookies, headers, "0482"), range(args.runs))
                )
        finally:
            client.post(base + "/auth/logout", timeout=10).raise_for_status()
    first = [item[1] for item in times if item[1] is not None]
    elapsed = [item[2] for item in times]
    results = [item[3] for item in times if item[3]]
    report = {
        "runs": args.runs,
        "concurrency": args.concurrency,
        "http_status": dict(Counter(item[0] for item in times)),
        "completed": len(results),
        "first_evidence_samples": len(first),
        "median_elapsed_ms": round(median(elapsed), 1),
        "p95_elapsed_ms": percentile(elapsed),
        "p95_first_evidence_ms": percentile(first),
        "outcomes": dict(Counter(item["outcome"] for item in results)),
        "stop_reasons": dict(
            Counter(item["abstention"]["code"] for item in results if item["abstention"])
        ),
        "routes": dict(Counter(item["telemetry"]["route"] for item in results)),
        "input_tokens": sum(item["telemetry"]["input_tokens"] for item in results),
        "output_tokens": sum(item["telemetry"]["output_tokens"] for item in results),
    }
    report["passed"] = (
        len(first) == len(results) == args.runs
        and report["p95_elapsed_ms"] <= args.max_p95_ms
        and report["p95_first_evidence_ms"] <= args.max_first_ms
        and not set(report["stop_reasons"]).intersection(
            {"deadline", "evidence_changed", "tool_unavailable", "invalid_result"}
        )
    )
    print(json.dumps(report, indent=2))
    if args.output:
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(report, target, indent=2)
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
