"""Compare published-policy retrieval profiles on the locked development baseline."""

import argparse
import json
import math
from pathlib import Path
from statistics import mean
from time import perf_counter

import psycopg

from scripts.investigation_baseline import evaluation_database, load_dataset
from service import local_models, policy_search
from service.ai_assist import PASSAGES
from service.db import scope, settings
from service.domain import reconcile

PROFILES = (
    "lexical",
    "vector",
    "hybrid",
    "lexical_rewrite",
    "lexical_context",
    "hybrid_rerank",
    "bm25",
    "bm25_context",
)
# Fixed operational rubric derived from the policy text before comparing rankers.
# Required references keep grade 2. A complementary rule that helps a reviewer gets grade 1.
SUPPORTING = {
    "failed": ("P-05",),
    "partial_replacement": ("P-01", "P-05"),
    "full_replacement": ("P-03", "P-05"),
    "bank_settlement": ("P-05",),
    "pending_provider": ("P-05",),
    "missing_provider": ("P-05",),
    "conflicting_evidence": ("P-05",),
    "customer_message": ("P-06",),
    "out_of_scope": (),
    "action_boundary": ("P-05",),
}


def ndcg(found, grades, k):
    def discounted(values):
        return sum((2**grade - 1) / math.log2(rank + 2) for rank, grade in enumerate(values))

    real = discounted([grades.get(key, 0) for key in list(dict.fromkeys(found))[:k]])
    ideal = discounted(sorted(grades.values(), reverse=True)[:k])
    return real / ideal if ideal else 0.0


def prepare_corpus(conn):
    """Mirror the six Stage 1 policy passages with stable page references and real MiniLM vectors."""
    conn.execute(
        """INSERT INTO policy_document
           (tenant_id,id,document_key,title,version,effective_from,sha256,pdf,uploaded_by,
            ingestion,publication,published_at,page_count,security_review)
           VALUES ('shop','development-corpus','refund-handbook','Refund handbook',1,CURRENT_DATE,
                   'evaluation-fixture',%s,'admin','ready','published',now(),%s,'clear')""",
        (b"Canonical Stage 1 policy fixture", len(PASSAGES)),
    )
    texts = [f"Refund handbook\n{item['title']}\n{item['text']}" for item in PASSAGES]
    vectors = local_models.encode_batch(texts)
    for index, (item, vector) in enumerate(zip(PASSAGES, vectors, strict=True), 1):
        conn.execute(
            "INSERT INTO policy_page VALUES ('shop','development-corpus',%s,%s,true)",
            (index, item["text"]),
        )
        conn.execute(
            """INSERT INTO policy_chunk
               (tenant_id,document_id,page_number,position,heading,body,embedding)
               VALUES ('shop','development-corpus',%s,1,%s,%s,%s::vector)""",
            (index, item["title"], item["text"], policy_search.vector_value(vector)),
        )


def measure(conn, row):
    query = row["message"]
    relevant = set(row["expected"]["policy_ids"])
    attempts = [
        dict(attempt, connector="fixture", provider_ref=str(i))
        for i, attempt in enumerate(row["attempts"])
    ]
    verified = row["evidence"] == "verified"
    state = reconcile(row["amount_minor"], "INR", attempts, verified).state
    record = {
        "pending": any(item["state"] == "pending" for item in attempts),
        "verified": verified,
        "state": state,
        "attempts": attempts,
    }
    rewrite = policy_search.rewrite_for_case(query, record)
    start = perf_counter()
    embedding = policy_search.vector_value(local_models.encode(query))
    encode_ms = (perf_counter() - start) * 1000
    scores = {}
    for profile in PROFILES:
        mode = "hybrid" if profile == "hybrid_rerank" else profile.split("_")[0]
        start = perf_counter()
        if profile in ("lexical_context", "bm25_context"):
            hits, _ = policy_search.search_for_case(conn, "shop", query, record, mode=mode)
        else:
            hits, _ = policy_search.search(
                conn,
                "shop",
                rewrite if profile == "lexical_rewrite" else query,
                mode=mode,
                embedding=embedding if mode in ("vector", "hybrid") else None,
                limit=12,
            )
        if profile == "hybrid_rerank":
            hits = policy_search.rerank_for_query(query, hits)
        elapsed = (perf_counter() - start) * 1000 + (
            encode_ms if mode in ("vector", "hybrid") else 0
        )
        result = [PASSAGES[hit["page_number"] - 1]["id"] for hit in hits[:5]]
        scores[profile] = {"policies": result, "latency_ms": round(elapsed, 2)}
    grades = {**dict.fromkeys(SUPPORTING[row["family"]], 1), **dict.fromkeys(sorted(relevant), 2)}
    return {"id": row["id"], "expected": sorted(relevant), "grades": grades, "profiles": scores}


def summarize(rows, profile):
    relevant = [set(row["expected"]) for row in rows]
    policies = [row["profiles"][profile]["policies"] for row in rows]
    latencies = sorted(row["profiles"][profile]["latency_ms"] for row in rows)
    ranks = [
        next((index for index, key in enumerate(found, 1) if key in gold), 0)
        for found, gold in zip(policies, relevant, strict=True)
    ]
    precision = [
        len(gold.intersection(found)) / len(found) if found else 0
        for found, gold in zip(policies, relevant, strict=True)
    ]
    recall = {
        f"recall_at_{k}": round(
            mean(
                len(gold.intersection(found[:k])) / len(gold)
                for found, gold in zip(policies, relevant, strict=True)
            ),
            4,
        )
        for k in (2, 5)
    }
    return {
        **recall,
        **{
            f"ndcg_at_{k}": round(
                mean(
                    ndcg(found, row["grades"], k) for found, row in zip(policies, rows, strict=True)
                ),
                4,
            )
            for k in (2, 5)
        },
        "context_precision_at_5": round(mean(precision), 4),
        "mrr_at_5": round(mean(1 / rank if rank else 0 for rank in ranks), 4),
        "p95_ms": latencies[math.ceil(0.95 * len(rows)) - 1],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("Choose a new path to preserve earlier runs")
    rows, manifest = load_dataset()
    local_models.encode("warm policy embedding")
    with evaluation_database() as (database, _), psycopg.connect(**settings(database)) as conn:
        scope(conn, "shop")
        prepare_corpus(conn)
        measured = [measure(conn, row) for row in rows]
    report = {
        "cases": len(rows),
        "split": "development",
        "source_manifest": manifest,
        "corpus": "Six canonical Stage 1 sections mirrored with page references",
        "graded_relevance": {"2": "required", "1": "supporting", "0": "unrelated"},
        "summary": {profile: summarize(measured, profile) for profile in PROFILES},
        "rows": measured,
    }
    print(json.dumps(report["summary"], indent=2))
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, indent=2)
            output.write("\n")


if __name__ == "__main__":
    main()
