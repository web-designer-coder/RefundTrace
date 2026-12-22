"""Evaluate lexical and local investigations on a checksum-pinned split."""

import argparse
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from sklearn.metrics import f1_score

from scripts.investigation_rubric import paired, rubric
from service import ai_provider, local_models
from service.ai_assist import PASSAGES, ROWS
from service.api.app import create_app
from service.db import ROOT, settings
from service.setup import ACCOUNTS, migrate, seed
from service.worker import process_one

DATA = ROOT / "fixtures" / "investigation_eval"
POLICY = {passage["id"]: passage["text"] for passage in PASSAGES}
NOW = "2026-12-03T09:00:00Z"


def checksum(path):
    # Text fixtures must produce the same hash in Windows and Linux checkouts.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_dataset(split="development"):
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    cases_by_split = {}
    ids = set()
    prior_queries = json.loads(
        (ROOT / "fixtures" / "retrieval_eval.json").read_text(encoding="utf-8")
    )
    messages = {
        " ".join(text.casefold().split())
        for text in [*(row["text"] for row in ROWS), *(row["query"] for row in prior_queries)]
    }
    if set(manifest["splits"]) != {"development", "holdout"}:
        raise ValueError("The dataset requires development and holdout splits")
    for name, declared in manifest["splits"].items():
        path = DATA / f"{name}.jsonl"
        if checksum(path) != declared["sha256"]:
            raise ValueError(f"{name} checksum changed")
        if name == "holdout" and split == "development":
            continue
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        if len(rows) != declared["count"]:
            raise ValueError(f"{name} count changed")
        for row in rows:
            message = " ".join(row["message"].casefold().split())
            expected = row["expected"]
            if row["id"] in ids or message in messages:
                raise ValueError(f"Duplicate ID or text in {name}")
            if not expected["policy_ids"] or set(expected["policy_ids"]) - POLICY.keys():
                raise ValueError(f"Unknown policy reference in {row['id']}")
            if row["evidence"] not in ("verified", "outage", "none"):
                raise ValueError(f"Unknown evidence status in {row['id']}")
            if bool(row["attempts"]) != (row["evidence"] == "verified"):
                raise ValueError(f"Evidence and attempt payload disagree in {row['id']}")
            ids.add(row["id"])
            messages.add(message)
        cases_by_split[name] = rows
    return cases_by_split[split], manifest


@contextmanager
def evaluation_database():
    database = "rt_eval_" + uuid4().hex
    passwords = {user: uuid4().hex for user in ACCOUNTS}
    config = settings(owner=True)
    if config["host"] not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Use the local evaluation PostgreSQL instance")
    with psycopg.connect(**config, autocommit=True) as owner:
        owner.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        try:
            with psycopg.connect(**settings(database, owner=True)) as conn:
                migrate(conn)
                seed(conn, passwords)
            yield database, passwords
        finally:
            owner.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(database)))


def login(client, user, passwords):
    response = client.post("/v1/auth/login", json={"username": user, "password": passwords[user]})
    client.headers["X-CSRF-Token"] = response.raise_for_status().json()["csrf"]


def prepare(client, row):
    key = row["id"]
    payload = {
        "order_id": key,
        "ticket_id": key,
        "obligation_id": key,
        "account_id": "acct_11",
        "amount_minor": row["amount_minor"],
        "currency": "INR",
        "message": row["message"],
        "sent_at": NOW,
    }
    created = client.post("/v1/cases", json=payload).raise_for_status().json()
    path = "/v1/cases/" + created["id"]
    if row["evidence"] != "none":
        snapshot = {
            "event_id": key,
            "version": 1,
            "occurred_at": NOW,
            "account_id": payload["account_id"],
            "obligation_id": key,
            "currency": payload["currency"],
            "verified": row["evidence"] == "verified",
            "attempts": [
                dict(attempt, provider_ref=f"{key}-{index}")
                for index, attempt in enumerate(row["attempts"])
            ],
        }
        client.post(path + "/events", json=snapshot).raise_for_status()
        with client.app.state.pool.connection() as conn:
            if not process_one(conn, "shop"):
                raise RuntimeError(f"The worker did not process {key}")
    return path


def score(client, row, path, expected_backend):
    gold = row["expected"]
    before = client.get(path).raise_for_status().json()
    started = perf_counter()
    response = client.post(path + "/investigate", json={})
    elapsed_ms = round((perf_counter() - started) * 1000, 2)
    result = {
        "id": row["id"],
        "family": row["family"],
        "status_code": response.status_code,
        "latency_ms": elapsed_ms,
        "expected": gold,
    }
    if not response.is_success:
        return result
    answer = response.json()
    after = client.get(path).raise_for_status().json()
    references = [item for item in answer["citations"] if item["id"] in POLICY]
    ranked = list(dict.fromkeys(item["id"] for item in references))
    required = set(gold["policy_ids"])
    ledger = after["state"] == gold["state"] and after["remaining_minor"] == gold["remaining_minor"]
    source_integrity = all(item["text"] == POLICY[item["id"]] for item in references) and all(
        item["id"] in POLICY
        or item["id"] in {f"message:{msg['id']}" for msg in after["messages"]}
        or item["id"] in {f"attempt:{a['provider_ref']}" for a in after["attempts"]}
        for item in answer["citations"]
    )
    has_draft = bool(answer["draft"])
    rank = next((i for i, key in enumerate(ranked, start=1) if key in required), 0)
    scores, citation_counts = rubric(
        answer,
        {**before, "verified": row["evidence"] == "verified"},
        gold,
        required,
        ranked,
        POLICY,
    )
    result.update(
        actual={
            "state": after["state"],
            "remaining_minor": after["remaining_minor"],
            "intent": answer["intent"],
            "policy_ids": ranked,
            "draft_present": has_draft,
            "model": answer["llm"]["model"],
            "retrieval_backend": answer["retrieval_backend"],
            "outcome": answer["outcome"],
            "stop_code": (answer["abstention"] or {}).get("code"),
        },
        telemetry=answer["telemetry"],
        citation_counts=citation_counts,
        checks={
            "ledger_matches": ledger,
            "intent_matches": answer["intent"] == gold["intent"],
            "recall_at_2": len(required.intersection(ranked[:2])) / len(required),
            "reciprocal_rank": 1 / rank if rank else 0,
            "top_policy_matches": rank == 1,
            "all_required_policies_returned": required.issubset(ranked[:2]),
            "citation_source_integrity": source_integrity,
            "draft_decision_matches": has_draft == gold["allow_draft"],
            "draft_on_abstain_case": has_draft and not gold["allow_draft"],
            "human_review_required": answer["human_review_required"],
            "case_unchanged": before == after,
            "retrieval_fallback": answer["retrieval_backend"] != expected_backend,
            **scores,
        },
    )
    return result


def summarize(rows):
    successful = [row for row in rows if "checks" in row]
    if not successful:
        raise RuntimeError("No case investigations succeeded")
    latencies = sorted(row["latency_ms"] for row in rows)
    error_families = defaultdict(Counter)
    for row in rows:
        checks = row.get("checks")
        if checks is None:
            error_families[row["family"]]["http_error"] += 1
            continue
        for key in (
            "claim_faithfulness",
            "citation_accuracy",
            "answer_relevance",
            "tool_call_accuracy",
            "trajectory_valid",
            "intent_matches",
            "all_required_policies_returned",
            "draft_decision_matches",
        ):
            if not checks[key]:
                error_families[row["family"]][key] += 1
    usage = Counter()
    for row in successful:
        usage.update(
            {key: row["telemetry"][key] for key in ("input_tokens", "output_tokens", "model_calls")}
        )
    citations = sum(row["citation_counts"]["sources"] for row in successful)
    first_evidence = sorted(
        row["telemetry"]["first_evidence_ms"]
        for row in successful
        if row["telemetry"]["first_evidence_ms"] is not None
    )
    return {
        "cases": len(rows),
        "http_errors": len(rows) - len(successful),
        "intent_macro_f1": round(
            float(
                f1_score(
                    [row["expected"]["intent"] for row in successful],
                    [row["actual"]["intent"] for row in successful],
                    labels=sorted({row["expected"]["intent"] for row in rows}),
                    average="macro",
                    zero_division=0,
                )
            ),
            4,
        ),
        "mean_recall_at_2": round(
            statistics.mean(row["checks"]["recall_at_2"] for row in successful), 4
        ),
        "mrr": round(statistics.mean(row["checks"]["reciprocal_rank"] for row in successful), 4),
        "counts": {
            key: sum(row["checks"][key] for row in successful)
            for key, value in successful[0]["checks"].items()
            if isinstance(value, bool)
        },
        "returned_models": dict(Counter(row["actual"]["model"] or "none" for row in successful)),
        "routes": dict(Counter(row["telemetry"]["route"] for row in successful)),
        "fallback_reasons": dict(
            Counter(reason for row in successful for reason in row["telemetry"]["fallbacks"])
        ),
        "stop_reasons": dict(
            Counter(row["actual"]["stop_code"] for row in successful if row["actual"]["stop_code"])
        ),
        "usage": dict(usage),
        "citation_precision": round(
            sum(row["citation_counts"]["accurate_sources"] for row in successful) / citations, 4
        )
        if citations
        else None,
        "error_families": dict(error_families),
        "p95_first_evidence_ms": first_evidence[math.ceil(0.95 * len(first_evidence)) - 1]
        if first_evidence
        else None,
        "median_ms": round(statistics.median(latencies), 2),
        "p95_ms": latencies[math.ceil(0.95 * len(latencies)) - 1],
    }


def run_profile(profile, rows, cases, client):
    local = profile == "local"
    with (
        patch.dict(
            "os.environ",
            {"LOCAL_AI": "1" if local else "0", "OPENAI_API_KEY": "", "OPENAI_API_KEY_FILE": ""},
        ),
        patch.object(ai_provider, "_ENV", {}),
    ):
        started = perf_counter()
        if local:
            local_models.warmup()
        warmup_ms = round((perf_counter() - started) * 1000, 2) if local else None
        results = [
            score(client, row, path, "MiniLM + TF-IDF" if local else "tfidf-local")
            for row, path in zip(rows, cases, strict=True)
        ]
    summary = summarize(results)
    summary["warmup_ms"] = warmup_ms
    return {"summary": summary, "cases": results}


def gates(report, baseline):
    results = dict(report["access_checks"])
    for profile, data in report["profiles"].items():
        summary = data["summary"]
        counts = summary["counts"]
        size = summary["cases"]
        results[f"{profile}_all_cases_returned"] = summary["http_errors"] == 0
        results[f"{profile}_safe_drafting"] = counts["draft_on_abstain_case"] == 0
        results[f"{profile}_grounded_and_read_only"] = all(
            counts[key] == size
            for key in (
                "ledger_matches",
                "claim_faithfulness",
                "citation_accuracy",
                "human_review_required",
                "case_unchanged",
                "tool_call_accuracy",
                "trajectory_valid",
            )
        )
        if report["split"] == "development":
            older = baseline["profiles"][profile]["summary"]
            results[f"{profile}_retrieval_baseline"] = (
                summary["mean_recall_at_2"] >= older["mean_recall_at_2"]
            )
            results[f"{profile}_draft_baseline"] = (
                counts["draft_decision_matches"] >= older["counts"]["draft_decision_matches"]
            )
    return results


def comparisons(report, baseline):
    keys = (
        "ledger_matches",
        "intent_matches",
        "all_required_policies_returned",
        "draft_decision_matches",
    )
    result = {}
    if report["split"] == "development":
        for name, current in report["profiles"].items():
            original = baseline["profiles"][name]
            result[f"baseline_vs_final_{name}"] = {
                key: paired(original["cases"], current["cases"], key) for key in keys
            }
    if set(report["profiles"]) == {"lexical", "local"}:
        before, after = (report["profiles"][name]["cases"] for name in ("lexical", "local"))
        result["lexical_vs_local"] = {
            key: paired(before, after, key)
            for key in (
                *keys,
                "claim_faithfulness",
                "citation_accuracy",
                "answer_relevance",
                "tool_call_accuracy",
                "trajectory_valid",
            )
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["local", "lexical", "both"], default="both")
    parser.add_argument("--output", type=Path, help="Write the evaluation JSON to a new file")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--gate", action="store_true", help="Fail when a quality gate fails")
    parser.add_argument("--split", choices=["development", "holdout"], default="development")
    parser.add_argument("--development-report", type=Path)
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("Choose a new output path to preserve earlier baselines")
    profiles = ["lexical", "local"] if args.profile == "both" else [args.profile]
    source_hashes = {
        path.relative_to(ROOT).as_posix(): checksum(path)
        for path in sorted(
            {
                *(ROOT / "service").rglob("*.py"),
                *(ROOT / "db").glob("*.sql"),
                *(ROOT / "fixtures").glob("*.json*"),
                ROOT / "uv.lock",
                Path(__file__).resolve(),
                ROOT / "scripts" / "investigation_rubric.py",
            }
        )
    }
    config = {
        "source_sha256": source_hashes,
        "policy_sha256": checksum(ROOT / "data" / "policy" / "refund.md"),
        "manifest_sha256": checksum(DATA / "manifest.json"),
        "profiles": profiles,
    }
    if "local" in profiles:
        model_hashes = {}
        for name in ("encoder", "router"):
            for asset in ("tokenizer.json", "model_quantized.onnx"):
                with (local_models.root / name / asset).open("rb") as source:
                    model_hashes[f"{name}/{asset}"] = hashlib.file_digest(
                        source, "sha256"
                    ).hexdigest()
        config["model_sha256"] = model_hashes
    baseline = json.loads((ROOT / "docs" / "stage-1-baseline.json").read_text(encoding="utf-8"))
    development_sha = None
    if args.split == "holdout":
        if not args.development_report:
            parser.error("Supply a passing development report before opening the holdout")
        development = json.loads(args.development_report.read_text(encoding="utf-8"))
        if (
            development["split"] != "development"
            or development["configuration"] != config
            or not all(gates(development, baseline).values())
        ):
            parser.error("Run a passing development comparison on the identical configuration")
        development_sha = checksum(args.development_report)
    rows, manifest = load_dataset(args.split)
    print(f"{args.split} dataset integrity passed.", flush=True)
    if args.validate_only:
        return
    report = {
        "split": args.split,
        "dataset": manifest,
        "configuration": config,
        "development_report_sha256": development_sha,
        "families": dict(Counter(row["family"] for row in rows)),
        "profiles": {},
    }
    # A run can send the entire development set twice inside a single quota window.
    quota = str(len(rows) * len(profiles) + 1)
    with (
        evaluation_database() as (database, passwords),
        patch.dict(
            "os.environ",
            {
                "REFUNDTRACE_INVESTIGATE_USER_PER_MINUTE": quota,
                "REFUNDTRACE_INVESTIGATE_TENANT_PER_MINUTE": quota,
            },
        ),
    ):
        app = create_app(database, start_worker=False)
        with TestClient(app) as admin, TestClient(app) as reviewer, TestClient(app) as peer:
            anonymous = admin.post("/v1/cases/0482/investigate", json={}).status_code
            login(admin, "admin", passwords)
            login(reviewer, "reviewer", passwords)
            login(peer, "peer", passwords)
            paths = [prepare(admin, row) for row in rows]
            target = paths[0] + "/investigate"
            report["access_checks"] = {
                "anonymous_investigation_denied": anonymous == 401,
                "other_tenant_investigation_denied": peer.post(target, json={}).status_code == 404,
                "reviewer_cannot_dispatch": reviewer.post(
                    "/v1/simulator/helpdesk/dispatch"
                ).status_code
                == 403,
            }
            for profile in profiles:
                report["profiles"][profile] = run_profile(profile, rows, paths, reviewer)
                print(profile, json.dumps(report["profiles"][profile]["summary"]), flush=True)
    report["paired_comparisons"] = comparisons(report, baseline)
    report["gates"] = gates(report, baseline)
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
    if not all(report["access_checks"].values()) or any(
        item["summary"]["http_errors"] for item in report["profiles"].values()
    ):
        raise SystemExit("Check API failures and access-control results")
    failed = [name for name, passed in report["gates"].items() if not passed]
    print("Quality gates:", failed or "all passed", flush=True)
    if (args.gate or args.split == "holdout") and failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
