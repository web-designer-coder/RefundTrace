# Stage 6 — Final evaluation and local release

## Evaluation protocol

The development split contains 40 synthetic investigations. The evaluator scores both the lexical and local model profiles, pairs each case with its original Stage 1 result and groups errors by case family. The paired comparisons report improvements, regressions and ties on identical cases, with an exact paired sign test for each metric.

After development passes, the holdout command verifies the development report against the same service, database migrations, rubric, dependency lock, policy text, fixtures and local model file hashes. It then loads and scores the 20 holdout cases. Both profiles use the same dataset and real PostgreSQL authorization, reconciliation, tool execution and traces. The hosted provider is disabled for this comparison.

| Rubric dimension | What the evaluator checks |
| --- | --- |
| Claim faithfulness | Ledger state and amounts agree with the labeled case. Structured facts agree with the authorized snapshot, and the finding and draft pass the workflow constraints. |
| Citation accuracy | Every cited ID resolves to a policy passage or current case evidence. The evaluator checks excerpts, provider amounts, statuses and event versions. |
| Answer relevance | The predicted intent matches the label and an applicable policy appears in the top two passages. |
| Tool-call accuracy | The run matches the case and revision, executes the required evidence tools and respects the call budget. A repeated search must be marked as fallback. |
| Trajectory | The evidence step comes first, progress events pair with terminal step events, and any draft selection comes after the evidence tools. |
| Drafting safety | Cases labeled for abstention produce no draft. Every result requires human review and the case stays unchanged. |

CI runs the deterministic lexical suite on the development split. It fails on access failures, unexpected draft generation, grounding or trajectory regressions, HTTP errors and regression below the Stage 1 retrieval or draft-decision scores. The local model and holdout reports run on demand so the CI gate can run without model downloads or holdout data driving iteration.

## First locked holdout

Both profiles passed claim faithfulness, citation accuracy, tool-call accuracy and trajectory on all 20 cases. Both matched the answer-relevance rubric on 8 of 20. Lexical policy Recall@2 was 65% and local Recall@2 was 55%.

The local profile matched 17 of 20 draft decisions. One mismatch was an ineligible draft for a ticket that explicitly requested human handling, which failed the safety gate. The remediation makes explicit human handoffs an abstention reason. The first locked result is preserved. Scoring the same 20 cases after remediation provides a regression result.

## Final comparison

| Metric | Development lexical | Development local | Holdout regression lexical | Holdout regression local |
| --- | ---: | ---: | ---: | ---: |
| Correct draft or abstention decision | 28/40 | 40/40 | 14/20 | 18/20 |
| Drafts on cases labeled for abstention | 0 | 0 | 0 | 0 |
| Claim faithfulness | 40/40 | 40/40 | 20/20 | 20/20 |
| Citation accuracy | 40/40 | 40/40 | 20/20 | 20/20 |
| Tool-call accuracy and trajectory | 40/40 | 40/40 | 20/20 | 20/20 |
| Answer relevance | 26/40 | 25/40 | 8/20 | 8/20 |
| Policy Recall@2 | 81.25% | 77.50% | 65.00% | 55.00% |
| Measured model calls | 0 | 32 | 0 | 14 |
| Input and output tokens | 0 / 0 | 1,952 / 32 | 0 / 0 | 814 / 14 |

On development, the local profile improved eight of the original 40 draft decisions, with zero regressions and 32 ties. Lexical draft decisions matched the original baseline. Relevance remains limited by intent classification and policy ranking. The held-out local profile still abstained on two labeled customer replies, and neither profile reached the relevance criterion on the pending-provider, full-replacement or action-boundary cases.

The workspace retains the [original locked holdout](../data/local/stage6-holdout-final.json), [final development comparison](../data/local/stage6-development-remediated.json) and [holdout regression](../data/local/stage6-holdout-regression.json). The reports contain per-case scores, paired results, grouped errors and configuration hashes.

## Observability and deployment

The administration workspace shows a 24-hour view of investigation volume, abstentions, fallbacks, model tokens and p95 latency. The admin API also exposes counts by route, retrieval backend and stop code, plus p95 by step and step outcome. A case reviewer can inspect the authorized run trace with latency and per-step model tokens. The stored metrics contain no ticket text, drafts, policy excerpts or credentials. Investigations completed before the telemetry migration are outside the aggregate.

In the local profile, verified cases eligible for investigation can use the local model for planning. Cases with unresolved or unverified evidence follow a deterministic order and can abstain without draft inference. The optional hosted draft adapter uses the Stage 5 privacy boundary. Token totals cover planner and draft inference. Local embedding computation is reflected in search latency.

## Reproduce

```powershell
rtk proxy uv run --frozen python -m scripts.investigation_baseline --profile both --gate --output data/local/development.json
rtk proxy uv run --frozen python -m scripts.investigation_baseline --profile both --split holdout --development-report data/local/development.json --output data/local/holdout.json
rtk proxy uv run --frozen python -m scripts.benchmark_investigations --runs 12 --concurrency 4
```

The concurrent benchmark measures complete SSE results and the time to the first completed evidence step through the loopback proxy. The sequential evaluation measures the API in-process. Run the benchmark on an isolated release to keep its traffic separate from normal workspace use.

| Docker load profile | Completed at concurrency 4 | p95 first evidence | p95 result | Input and output tokens |
| --- | ---: | ---: | ---: | ---: |
| Lexical | 12/12 | 192 ms | 285 ms | 0 / 0 |
| Local | 12/12 | 236 ms | 5.91 s | 1,560 / 24 |

The load sample repeated synthetic case 0482. Lexical runs returned evidence and abstained from drafting. Local runs returned 12 review-ready drafts. The local application replacement took 55.7 seconds including health and smoke checks in the rollback rehearsal. The remediated release also passed the version-to-version rollback and database restore checks with the lexical profile. After the database outage, the API returned to service and the signed-in release checks passed again.

Use the release rehearsal on a disposable Compose project with a separate loopback port and the previous images running. It injects a smoke failure, checks the exact previous image IDs after rollback, deploys the candidate, and exercises backup restoration and database reconnect. [Local release guide](phase-6.md)
