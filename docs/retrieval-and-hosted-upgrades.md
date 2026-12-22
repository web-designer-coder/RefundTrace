# Retrieval and hosted model upgrades

## BM25 and graded retrieval evaluation

PostgreSQL calculates Okapi BM25 using token frequencies, chunk lengths and document frequency from the caller's published, current policy corpus. Select `POLICY_SEARCH_MODE=bm25` to use it. The search shares the existing tenant, version and publication controls with lexical and vector search.

The comparison uses 40 development cases. The graded rubric assigns 2 to required policy references, 1 to supporting references selected from the policy text by case family, and 0 to unrelated passages. nDCG measures graded ranking quality. Recall@2 counts required references only.

| Profile | Required Recall@2 | nDCG@5 | MRR@5 | Search p95 |
| --- | ---: | ---: | ---: | ---: |
| Guarded lexical | 81.25% | 0.7429 | 0.7417 | 10.04 ms |
| BM25 | 75.00% | 0.7625 | 0.7829 | 8.43 ms |
| BM25 with guarded rewrite | 80.00% | 0.7803 | 0.7883 | 15.22 ms |

Guarded lexical remains the default because it found the most required evidence within the first two results. BM25 with the case rewrite is selectable for further comparison. The holdout was not used to select the ranking. [Development retrieval report](../data/local/bm25-final.json)

## Native function calls and defensive coverage

The investigation always reads the authorized case evidence first. With the optional hosted planner enabled, the OpenAI Responses API selects one strict-schema function from the two remaining read tools. The workflow binds its authenticated case and revision, runs the chosen read locally, and completes the other required read. The provider sees only a bounded count of verified attempts during planning. The workflow falls back to rule ordering when the planner is unavailable or returns an invalid result. [OpenAI function calling guide](https://developers.openai.com/api/docs/guides/function-calling)

Defensive tests cover unrecognized functions, out-of-contract arguments, multiple calls, cross-tenant requests and an untrusted ticket reaching neither planning nor approval. Drafts still require a human review and the existing approval workflow.

For a developer backend, explicitly set `LOCAL_AI=0`, `OPENAI_NATIVE_TOOLS=1`, and a real `OPENAI_API_KEY` or `OPENAI_API_KEY_FILE` when an authorized live run is desired. The loopback release uses `REFUNDTRACE_HOSTED_API_KEY` as its explicit opt-in credential, plus the same model and feature settings. Leave the credential unset for the local demo.

## Cost and latency evaluation

The application estimates hosted investigation charges from observed input, cached-input and output tokens using the standard text rate schedule. Estimates cover priced Responses API planning and drafting calls. Unknown models, unsupported tiers and missing usage remain unpriced. Telemetry separates local compute from provider charges and does not use provider invoice data. [OpenAI standard API pricing](https://developers.openai.com/api/docs/pricing)

The offline evaluator runs the same synthetic development cases through lexical, local-model and simulated hosted profiles. The simulated profile exercises the actual Responses adapter and safety checks with fixed response and usage fixtures. Its timing is application-side. The optional `--live-hosted` flag uses an explicitly configured provider key and may incur charges. [Cost and latency comparison](../data/local/hosted-tradeoffs-final.json)

| Profile | Draft or abstain correct | Answer relevance | Investigation p95 | Estimated provider cost |
| --- | ---: | ---: | ---: | ---: |
| Lexical | 28/40 | 26/40 | 210 ms | No provider calls |
| Local model | 40/40 | 25/40 | 1.31 s | Local compute unpriced |
| Simulated hosted | 40/40 | 26/40 | 242 ms | $0.004608 across 20 priced requests |

The 20 routed requests averaged an estimated $0.0002304. The observed result exercises the application and cost accounting. Provider latency, model quality and actual billed cost require a live evaluation.

```powershell
rtk proxy uv run --frozen python -m scripts.evaluate_policy_search --output data/local/retrieval-comparison.json
rtk proxy uv run --frozen python -m scripts.evaluate_hosted_tradeoffs --output data/local/hosted-comparison.json
rtk proxy uv run --frozen pytest -q tests/test_native_tools.py tests/test_policy_documents.py tests/test_investigation_rubric.py
```
