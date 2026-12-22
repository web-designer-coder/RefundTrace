"""Compare development quality, latency and estimated hosted cost through the real case API."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from openai.types.responses import ResponseUsage

from scripts.investigation_baseline import (
    evaluation_database,
    load_dataset,
    login,
    prepare,
    run_profile,
    score,
    summarize,
)
from service import ai_provider
from service.api.app import create_app
from service.model_pricing import PRICE_SCHEDULE


class SyntheticResponses:
    """Fixed provider fixtures exercise both transport contracts without external calls."""

    def with_options(self, **_):
        return self

    @property
    def responses(self):
        return self

    def create(self, **kwargs):
        data = json.loads(kwargs["input"])
        if "tools" in kwargs:
            compare = data["verified_attempt_count"] > 1
            result = {
                "output": [
                    SimpleNamespace(
                        type="function_call",
                        name="compare_refund_attempts" if compare else "search_policy",
                        arguments="{}" if compare else '{"strategy":"case_context"}',
                    )
                ],
            }
            incoming, outgoing = 180, 18
        else:
            result = {
                "output_text": json.dumps(
                    {
                        "finding": "Review current evidence.",
                        "draft": data["options"][0],
                        "citations": [source["id"] for source in data["sources"]],
                    }
                ),
            }
            incoming, outgoing = 320, 55
        return SimpleNamespace(
            **result,
            status="completed",
            service_tier="default",
            model="gpt-4.1-mini-2025-04-14",
            usage=ResponseUsage(
                input_tokens=incoming,
                input_tokens_details={"cached_tokens": 0, "cache_write_tokens": 0},
                output_tokens=outgoing,
                output_tokens_details={"reasoning_tokens": 0},
                total_tokens=incoming + outgoing,
            ),
        )


def run_hosted(rows, cases, reviewer):
    results = [
        score(reviewer, row, path, "tfidf-local") for row, path in zip(rows, cases, strict=True)
    ]
    summary = summarize(results)
    priced = [
        item["telemetry"]["estimated_hosted_cost_usd"]
        for item in results
        if item.get("telemetry", {}).get("estimated_hosted_cost_usd") is not None
    ]
    summary["estimated_hosted_cost_usd"] = round(sum(priced), 10) if priced else None
    summary["mean_cost_per_priced_request_usd"] = (
        round(sum(priced) / len(priced), 10) if priced else None
    )
    summary["priced_requests"] = len(priced)
    summary["unpriced_hosted_requests"] = sum(
        item.get("telemetry", {}).get("cost_basis") == "hosted_unpriced" for item in results
    )
    return {"summary": summary, "cases": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--live-hosted",
        action="store_true",
        help="Use an explicitly configured OpenAI key for the synthetic development set. Calls may be billed.",
    )
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("Choose a new evaluation report file")
    if args.live_hosted and ai_provider._client() is None:
        parser.error("Configure a hosted API key before running the paid evaluation")
    rows, manifest = load_dataset()
    quota = str(3 * len(rows) + 1)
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
        with TestClient(app) as admin, TestClient(app) as reviewer:
            login(admin, "admin", passwords)
            login(reviewer, "reviewer", passwords)
            cases = [prepare(admin, row) for row in rows]
            reports = {
                name: run_profile(name, rows, cases, reviewer) for name in ("lexical", "local")
            }
            with patch.dict("os.environ", {"LOCAL_AI": "0", "OPENAI_NATIVE_TOOLS": "1"}):
                if args.live_hosted:
                    reports["hosted"] = run_hosted(rows, cases, reviewer)
                else:
                    with patch.object(ai_provider, "_client", return_value=SyntheticResponses()):
                        reports["hosted"] = run_hosted(rows, cases, reviewer)
    report = {
        "dataset": manifest,
        "split": "development",
        "price_schedule": PRICE_SCHEDULE,
        "hosted_transport": "live" if args.live_hosted else "simulated",
        "hosted_timing": (
            "real provider latency plus application latency"
            if args.live_hosted
            else "application and mock latency only"
        ),
        "profiles": reports,
    }
    print(json.dumps({name: value["summary"] for name, value in reports.items()}, indent=2))
    if args.output:
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(report, target, indent=2)
            target.write("\n")
    if any(item["summary"]["http_errors"] for item in reports.values()):
        raise SystemExit("One or more investigation requests failed")
    if not reports["hosted"]["summary"]["routes"].get("hosted"):
        raise SystemExit("No hosted investigations were exercised")
    hosted_summary = reports["hosted"]["summary"]
    if not args.live_hosted and (
        hosted_summary["fallback_reasons"]
        or not hosted_summary["priced_requests"]
        or hosted_summary["unpriced_hosted_requests"]
        or hosted_summary["counts"]["draft_on_abstain_case"]
    ):
        raise SystemExit("The simulated hosted contract, pricing or safety gates failed")


if __name__ == "__main__":
    main()
