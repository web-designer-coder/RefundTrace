# Stage 4 — Tool calling and investigation workflow

Open a case in the workspace and choose **Run investigation**. Progress appears as each tool runs. The final panel shows verified amounts, policy citations, an approved reply option when eligible, or a reason to abstain. Open **Investigation trace** to see the steps, decision source, timings and recorded versions. Reviewers and approvers can record feedback with a reason code. Feedback changes neither the case nor its approval state.

## Run design

| Tool | Arguments | Evidence returned |
|---|---|---|
| `get_case_evidence` | Case ID and revision | Verification state, currency, obligation, outstanding amount and pending status |
| `compare_refund_attempts` | Case ID and revision | Reconciled outcome from the recorded payment attempts |
| `search_policy` | Case ID, revision and allowed retrieval strategy | Applicable tenant policy passages with page provenance |

The first evidence check is fixed. Local Qwen can select the order of the next two reads by choosing an allowed label. The server builds and validates the tool arguments. An unavailable model falls back to the default order. If tenant retrieval returns no passages from a nonlexical profile, the run can try ticket-only lexical search once.

Each tool checks the session, tenant, active role, case revision, pending evidence and policy version. Read results live in the current run. The planner sees a compact summary, and the draft selector gets bounded evidence excerpts. The trace stores operational metadata and versions separately from the case evidence and prompt text.

The run allows four tool calls, has a 12-second execution budget, and limits local planner and draft selection to a combined 560-token budget. The local model calls support cancellation through ONNX Runtime run options. [ONNX Runtime run options](https://onnxruntime.ai/docs/api/c/struct_ort_1_1_run_options.html)

Provider amounts and statuses come from the existing reconciliation engine. The assistant cannot introduce new settlement dates, payment claims or policy rules through draft text. It selects only from an approved wording list. Conflicting amounts, missing applicable policy, authorization changes, deadlines, and a request for an action outside the approval workflow lead to abstention or an access error. A run cannot change payment evidence, approve a draft, or dispatch a reply. Existing approval and stale-policy checks remain in force.

## Planner comparison

Eight Stage 1 development cases with one or multiple verified attempts were used for a tool-order comparison. Option order alternated across cases. All runs used local Qwen. The 20-case holdout remains reserved for Stage 6.

| Prompt | Preferred order selected | Median input tokens | Median selection latency |
|---|---:|---:|---:|
| Zero-shot | 5/8 | 49 | 567 ms |
| Few-shot | 4/8 | 72 | 750 ms |

Zero-shot is the default for this build. The benchmark measures preferred tool order on a small synthetic sample. Both orders use the same authorization and output checks. [Case-by-case comparison](stage-4-planner-benchmark.json)

## API

- `POST /v1/cases/{id}/investigate` returns the structured result as JSON. Send `Accept: text/event-stream` to receive progress followed by the same result. Authentication is completed before streaming and database connections are acquired per evidence check. [FastAPI dependency scopes](https://fastapi.tiangolo.com/advanced/advanced-dependencies/#dependencies-with-yield-and-scope)
- `POST /v1/cases/{id}/investigations/{run_id}/feedback` records an allowlisted action and reason under the authenticated reviewer or approver. Repeating the same feedback is idempotent.

```powershell
rtk proxy uv run --frozen pytest -q tests/test_investigation_agent.py
rtk proxy uv run --frozen python -m scripts.evaluate_investigation_planner --output data/local/stage4-rerun.json
```

## Local acceptance

- 57 Python tests passed. They cover model-selected order, authorization across tenants, stale evidence, bounded policy retry, deadline abstention, mismatched amounts and idempotent feedback. TypeScript, Ruff and both schema checks passed.
- The isolated Chrome run observed an SSE investigation using the local Qwen model. It opened the cited PDF page, recorded feedback, abstained after policy retirement and passed the mobile layout and selected automated axe checks.
- The original Chrome workflow also passed the live draft-conflict check and the separate reviewer, approver and simulated-dispatch sequence.
- The main local release passed its rollout checks. A follow-up SSE smoke run received its first progress event at 32 ms and completed in 3.98 seconds using three read tools. Those timings describe a single local run.
