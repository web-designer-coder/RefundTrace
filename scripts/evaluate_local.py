"""Measure actual CPU model inference over the synthetic policy queries."""

import json
import os
from statistics import median
from time import perf_counter

from service.ai_assist import ROOT, assist
from service.local_models import rank


def main():
    os.environ["LOCAL_AI"] = "1"
    rows = json.loads((ROOT / "fixtures/retrieval_eval.json").read_text())
    hits = 0
    hits2 = 0
    times = []
    for row in rows:
        start = perf_counter()
        result = assist(row["query"])
        times.append(round((perf_counter() - start) * 1000, 2))
        assert "MiniLM" in result["retrieval_backend"]
        ids = [s["id"] for s in result["citations"]]
        hits += ids[0] == row["expected"]
        hits2 += row["expected"] in ids
    options = [
        "We are checking the provider record.",
        "We are reviewing your refund request and will follow up after verification.",
    ]
    payload = {
        "case": {"reason": "The original attempt failed."},
        "options": options,
        "sources": result["citations"],
    }
    runs = [rank(payload) for _ in range(3)]
    assert all(r["draft"] in options for r in runs)
    print(
        json.dumps(
            {
                "queries": len(rows),
                "top1": hits,
                "top2": hits2,
                "retrieval_median_ms": median(times),
                "retrieval_cold_ms": times[0],
                "cpu_llm_runs": [r["usage"] for r in runs],
            },
            indent=2,
        )
    )
    if hits2 != len(rows):
        raise SystemExit("Check missed policy evidence")


if __name__ == "__main__":
    main()
