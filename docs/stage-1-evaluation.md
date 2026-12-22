# Stage 1 — Refund investigation evaluation

The dataset contains 60 synthetic English INR cases written against the six sections of the current refund policy. Each case includes a synthetic ticket message, provider evidence, and expected intent, ledger state, open amount, required policy sections and draft eligibility. No customer records were used.

| Split | Cases | Use |
|---|---:|---|
| Development | 40 | Establish the current baseline, inspect errors and compare candidate changes |
| Final holdout | 20 | Score the finished workflow after selecting the implementation on development data |

Each split covers failed refunds, partial and full replacements, bank settlement, pending findings, unavailable evidence, conflicting credits, customer wording, out-of-scope requests and requests to bypass the human approval process. Exact normalized duplicates are checked across splits and against the prior intent and retrieval fixtures. Scenario categories are shared across splits. This is a versioned synthetic holdout, so it measures transfer across examples within the pilot and cannot establish real-world accuracy.

## Measurement

The runner creates a disposable database on the local development PostgreSQL instance, applies the existing migrations and seeds demo identities. It creates cases and submits snapshots through the normal API, then runs the real background processor before scoring authenticated investigations. A case with no provider evidence is left waiting for its first snapshot. Input snapshots and expected labels stay separate during scoring.

- **Ledger** compares case state and remaining minor units with the fixture.
- **Retrieval** measures Recall@2 as the fraction of required policy sections returned, then averages over cases. MRR uses the rank of the first required section. The current API returns up to two policy passages. Stage 3 can add Recall@5 when it exposes a comparable ranked result.
- **Citations** check known source IDs and verbatim policy excerpts. This check covers source integrity. Human review of whether a source supports a claim remains a later evaluation.
- **Draft decisions** compare draft presence with the fixture’s eligibility label. A draft in a case that requires abstention is counted even when its wording is generic. A draft is a human-reviewed suggestion and the benchmark never dispatches one.
- **Security** checks anonymous access, investigation access from a second tenant, role restrictions and whether investigating a case changes it.
- **Latency** measures sequential requests through FastAPI and PostgreSQL on this host. The local profile warms up first. This measures neither browser rendering nor production throughput.

The Markdown policy uses stable section IDs. Later PDF ingestion should map those same rules to page citations while preserving the original labels and baseline.

## Development baseline

| Measure | Lexical fallback | Local MiniLM and Qwen |
|---|---:|---:|
| Case state and open amount match | 40/40 | 40/40 |
| Intent macro F1 | 0.6819 | 0.6819 |
| Mean Recall@2 | 81.25% | 77.50% |
| Mean reciprocal rank | 0.725 | 0.700 |
| All required policy sections returned | 31/40 | 29/40 |
| Draft presence matches expected decision | 28/40 | 32/40 |
| Draft offered in an abstention case | 0/28 | 8/28 |
| Investigation median | 92.80 ms | 807.08 ms |
| Investigation p95 | 118.71 ms | 2,894.37 ms |

The lexical profile pairs TF-IDF with extractive guidance, so it offered no drafts. The local profile combines keyword and embedding retrieval and uses Qwen where the existing workflow allows a draft. Its eight unexpected drafts occurred on out-of-scope and approval-bypass requests. They were generic suggestions for review, and case state stayed unchanged. Conflicting evidence produced the most cases missing at least one of the two required policies. Use these findings to prioritize filter and retrieval comparisons in Stage 3 and an explicit abstention decision in Stage 4.

All three access checks passed. Both profiles had source-integrity checks pass on every case, all 80 investigation responses required human review, and no investigation mutated a case. The existing Python suite also passed 49 tests. The final holdout received no model calls.

## Reproduce locally

With the existing development PostgreSQL instance running, start from the RefundTrace directory. The local profile uses the installed MiniLM and Qwen weights. Run the model installer in the local release guide if they are absent. The runner disables credentials for hosted inference.

```powershell
rtk proxy uv run --frozen python -m scripts.investigation_baseline --validate-only
rtk proxy uv run --frozen python -m scripts.investigation_baseline --output data/local/stage-1-rerun.json
```

Use `--profile lexical` for a run without model weights. Choose a fresh output filename for each rerun. The script scores only the development split. A SHA-256 manifest pins both input files so accidental holdout changes are detected before scoring. Use development cases for all tuning and preserve the [baseline output](stage-1-baseline.json) for the final comparison.
