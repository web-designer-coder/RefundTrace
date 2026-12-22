"""Compare local zero-shot and few-shot tool ordering on development cases."""

import argparse
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from scripts.investigation_baseline import load_dataset
from service import local_models
from service.domain import reconcile
from service.investigation_agent import LOCAL_MODEL, POLICY_PROMPT, planner_prompt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("Choose a new output path")
    rows, manifest = load_dataset()
    # Check both one- and multiple-attempt cases. Blocked cases terminate independently of ordering.
    samples = [row for row in rows if row["expected"]["allow_draft"]][:8]
    local_models.load("router")
    results = []
    for index, row in enumerate(samples):
        attempts = [
            dict(item, provider_ref=str(i), connector="development")
            for i, item in enumerate(row["attempts"])
        ]
        state = reconcile(row["amount_minor"], "INR", attempts, True).state
        record = {"state": state, "attempts": attempts, "verified": True}
        expected = "compare_refund_attempts" if len(attempts) > 1 else "search_policy"
        options = ["compare_refund_attempts", "search_policy"]
        if index % 2:
            options.reverse()
        result = {"case": row["id"], "preferred_first_tool": expected}
        for profile in ("zero_shot", "few_shot"):
            choice, usage = local_models.pick_label(
                planner_prompt(record, options, few_shot=profile == "few_shot"),
                "AB",
                deadline=perf_counter() + 12,
                token_limit=224,
            )
            result[profile] = {
                "tool": options[choice],
                "correct": options[choice] == expected,
                **usage,
            }
        results.append(result)
    summary = {
        profile: {
            "correct": sum(row[profile]["correct"] for row in results),
            "median_input_tokens": median(row[profile]["input_tokens"] for row in results),
            "median_ms": median(row[profile]["latency_ms"] for row in results),
        }
        for profile in ("zero_shot", "few_shot")
    }
    report = {
        "model": LOCAL_MODEL,
        "prompt_version": POLICY_PROMPT,
        "split": "development",
        "count": len(results),
        "manifest_version": manifest["version"],
        "summary": summary,
        "results": results,
    }
    print(json.dumps(summary, indent=2))
    if args.output:
        with args.output.open("x", encoding="utf8") as target:
            json.dump(report, target, indent=2)
            target.write("\n")


if __name__ == "__main__":
    main()
