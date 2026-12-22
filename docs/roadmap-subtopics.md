# RefundTrace against the AI Engineer Roadmap

This crosswalk covers all 160 subtopics in PDF order. **Implemented** means the project has a concrete implementation. **Partial** identifies narrower coverage or an adapter awaiting validation. **Missing** means the capability is absent. **Concept** identifies something to understand for interviews or explain about an existing model. Stage numbers refer to the 14-day enhancement plan. Stage 1 evaluation is already complete.

Project evidence comes from the [local acceptance review](acceptance-recheck.md), the [Stage 1 baseline](stage-1-evaluation.md), and the code linked below. The roadmap’s eight practice projects serve as examples. The rightmost column applies the concepts to the existing refund investigation product.

## 01. Backend

| # | Roadmap subtopic | Status | RefundTrace evidence and next step |
|---:|---|---|---|
| 1 | HTTP & REST | Implemented | FastAPI handles case resources, events and investigations through HTTP. |
| 2 | API design | Implemented | Versioned endpoints, pagination, request validation and structured errors. Add policy upload and publishing contracts in Stage 2. |
| 3 | Auth: JWT / OAuth | Partial | Revocable cookie sessions, CSRF and roles work. JWT and OAuth/OIDC are absent. Enterprise SSO is a later FDE extension. |
| 4 | Postgres | Implemented | PostgreSQL stores cases, evidence, approvals, audit entries and account records. Stage 2 adds policy documents. |
| 5 | Indexes | Implemented | Case, audit and pending-inbox indexes exist. Stage 3 measures full-text and vector search plans. |
| 6 | Transactions | Implemented | Evidence changes and audit entries commit together. Approval and dispatch use row locks and revision checks. |
| 7 | Redis caching | Missing | Embedding caches are process-local. Consider Redis only when multiple replicas need shared caching or quotas. |
| 8 | Rate limiting | Partial | Login attempts are limited in PostgreSQL. Stage 5 adds per-user and per-tenant investigation quotas with HTTP 429. |
| 9 | Message queues | Implemented | A durable PostgreSQL inbox and outbox carry work. AI jobs currently execute in the request path. |
| 10 | Background jobs | Implemented | A worker processes provider snapshots. Stage 2 can reuse the queue pattern for document ingestion. |
| 11 | Webhooks | Implemented | Signed synthetic and Stripe SDK paths exist. A live Stripe sandbox round trip still needs credentials. |
| 12 | Idempotency | Implemented | Provider events deduplicate and repeated approvals use an idempotency key. Stage 2 adds document deduplication by checksum. |
| 13 | Retries & backoff | Implemented | Event processing backs off on retryable failures and quarantines exhausted jobs. Apply explicit retry rules to new ingestion jobs. |
| 14 | Timeouts | Implemented | Provider calls have timeouts. Stage 4 adds a total deadline across an investigation's tool calls. |
| 15 | WebSockets / SSE | Implemented | SSE keeps the workspace synchronized, with polling as fallback. WebSockets are unnecessary for the current server-to-browser update flow. |
| 16 | Docker | Implemented | The isolated Compose deployment runs web, API, migrations and PostgreSQL. |
| 17 | CI / CD | Partial | GitHub Actions is defined and tested pieces run locally. Hosted CI and remote deployment remain unverified. Stage 6 extends the evaluation checks. |
| 18 | Logging | Implemented | Structured request logs and workflow audit entries exist. Stage 4 adds investigation-level correlation. |
| 19 | Metrics & alerts | Partial | Health probes, local measurements and a CloudWatch alarm template exist. Stage 6 adds model and retrieval metrics. External alert delivery is unverified. |
| 20 | Load balancing | Missing | The release uses one API instance. Revisit with a multi-replica load test. |

Project references · [backend and deployment acceptance](acceptance-recheck.md), [authentication](../service/auth.py), [worker](../service/worker.py).

## 02. LLM

| # | Roadmap subtopic | Status | RefundTrace evidence and next step |
|---:|---|---|---|
| 1 | Tokenization | Implemented | The Hugging Face tokenizer feeds quantized ONNX models. Local inference reports input and output token counts. |
| 2 | Transformers | Implemented | MiniLM encodes text and Qwen selects an approved reply. The project runs pretrained checkpoints. |
| 3 | Self-attention | Concept | Explain attention inside the checkpoints and how input length affects inference. |
| 4 | Context window | Partial | Embedding inputs are truncated. Stage 4 budgets context for policy passages, evidence and tool results separately. |
| 5 | KV cache | Partial | The local Qwen ONNX call supplies empty past-key/value tensors for one selection. Reuse across decoding steps is absent. |
| 6 | Temperature & top-p | Missing | Local Qwen chooses the highest-scoring allowed label. Stage 6 can compare sampling settings with fixed cases if a supported generation profile is available. |
| 7 | System prompts | Implemented | Local and hosted prompts define role and output limits. Stage 4 gives these prompts explicit versions. |
| 8 | Few-shot prompting | Missing | Stage 4 can add a few examples of correct abstention and tool choice, then compare against the no-example development baseline. |
| 9 | Structured outputs | Partial | Hosted JSON is validated and local output is restricted to allowed labels. Stage 4 adds explicit Pydantic schemas for tool arguments and investigation findings. |
| 10 | Function calling | Missing | Stage 4 lets the model select read-only case, payment evidence and policy tools with validated arguments. |
| 11 | Reasoning models | Missing | The current local checkpoint is used for draft selection. Compare a reasoning model only if hard cases justify it. |
| 12 | Prompt caching | Missing | Measure repeated-prefix benefits separately when a supported provider is configured. |
| 13 | Token pricing | Partial | Local token usage is recorded. Stage 6 reports hosted costs only when measured and separates local compute. |
| 14 | Hallucinations | Partial | Draft text is constrained and source IDs are checked. Stage 6 evaluates whether the cited source supports each claim. |
| 15 | Multimodal input | Missing | Stage 2 parses PDFs into text and page references. Direct image, scan or audio model input is a separate capability. |
| 16 | Streaming | Missing | Workspace SSE carries case updates. Stage 4 can stream investigation progress. Generation token streaming is a later option. |
| 17 | Fine-tune vs prompt | Concept | Compare baseline prompts and retrieval on fixed cases before spending effort on fine-tuning. |
| 18 | LoRA | Missing | Keep as a separate model-training experiment if later evals show persistent behavioral errors. |
| 19 | Quantization | Implemented | MiniLM and Qwen run prequantized ONNX artifacts on CPU. Compare memory and latency against another precision only if useful. |
| 20 | Distillation | Missing | Defer teacher-to-student training. Current work uses small pretrained models. |

Project references · [CPU inference](../service/local_models.py), [hosted adapter](../service/ai_provider.py), [investigation endpoint](../service/api/cases.py).

## 03. RAG

| # | Roadmap subtopic | Status | RefundTrace evidence and next step |
|---:|---|---|---|
| 1 | Embeddings | Implemented | MiniLM embeddings run locally. Stage 2 embeds tenant documents at indexing time. |
| 2 | Cosine similarity | Implemented | The current retriever computes normalized vector similarity. Stage 3 compares against PostgreSQL vector search. |
| 3 | Chunking | Partial | The baseline splits Markdown by policy headings. Stage 2 introduces versioned page-aware passages. |
| 4 | Vector databases | Missing | The baseline holds vectors in memory. Stage 3 persists document chunks and vectors in PostgreSQL. |
| 5 | pgvector | Missing | Stage 3 adds pgvector for stored policy embeddings and similarity queries. |
| 6 | HNSW index | Missing | Stage 3 benchmarks exact search first. Compare HNSW on a large enough corpus and with tenant/version filtering. |
| 7 | Metadata filters | Partial | Case access and workspace guidance are tenant-scoped. Stage 3 filters document retrieval by tenant, publication, effective date and version. |
| 8 | BM25 | Missing | The baseline uses TF-IDF. Stage 3 can compare PostgreSQL full-text ranking and an explicit BM25 baseline while labeling them separately. |
| 9 | Hybrid search | Implemented | TF-IDF and MiniLM scores are blended locally. Stage 3 compares lexical, vector and hybrid variants on the same development split. |
| 10 | Reranking | Missing | Stage 3 tests reranking on conflicting and multi-policy cases and reports the latency trade-off. |
| 11 | Query rewriting | Missing | Stage 3 tests a version that adds normalized case intent and payment-state terms before retrieval. Keep it only if it improves coverage. |
| 12 | HyDE | Missing | Defer generated-query expansion while testing the simpler retrieval variants. |
| 13 | Contextual retrieval | Partial | Existing embeddings include headings. Stage 3 measures adding section ancestry and short document context to each passage. |
| 14 | Parent-child chunks | Missing | Stage 3 can match smaller passages and return the parent policy section when the surrounding text is needed. |
| 15 | Document parsing | Missing | Stage 2 extracts PDF text and page references, shows a preview and flags unreadable pages. OCR is a later option if scans are common. |
| 16 | Citations | Partial | Case evidence and policy section IDs are returned. Stages 2–3 add page provenance and clickable citations. |
| 17 | GraphRAG | Missing | Defer a graph until evidence questions need multi-hop relationships across documents or accounts. |
| 18 | Agentic RAG | Missing | Stage 4 lets the investigation choose whether to retrieve again when a required rule is missing. |
| 19 | Recall@k | Implemented | Stage 1 measured Recall@2. Stage 3 adds Recall@5 once the retriever exposes five candidates. |
| 20 | MRR & nDCG | Partial | MRR is reported. Stage 3 can add nDCG using graded relevance for supporting and required policies. |

Project references · [retriever](../service/ai_assist.py), [Stage 1 metrics](stage-1-evaluation.md).

## 04. AI Agents

| # | Roadmap subtopic | Status | RefundTrace evidence and next step |
|---:|---|---|---|
| 1 | Tool calling | Missing | Stage 4 exposes validated read-only tools for the case, payment attempts and policy retrieval. |
| 2 | Agent loop | Missing | Stage 4 adds a bounded tool-call and observation loop with a clear terminal result. |
| 3 | ReAct | Missing | Stage 4 can alternate tool selection and observations and expose the observable actions and evidence in traces. |
| 4 | Planning | Partial | The endpoint emits a fixed investigation plan. Stage 4 lets observations determine the next safe step. |
| 5 | Reflection | Missing | Add a citation and completeness check before finalizing. Measure whether one bounded retry helps. |
| 6 | Short-term memory | Missing | Carry only tool results and needed state within the current run. |
| 7 | Long-term memory | Missing | Cases and audits persist. Keep model memory separate and defer cross-case memory unless there is a defined need and retention rule. |
| 8 | MCP servers | Missing | A later FDE extension can publish tenant-authorized read-only tools through MCP. |
| 9 | MCP clients | Missing | Start with in-process tools. Add an MCP client when a real external integration requires it. |
| 10 | Context engineering | Partial | Investigations supply case facts and cited passages. Stage 4 adds relevance filters, context limits and provenance. |
| 11 | Context compaction | Missing | Compact large tool outputs when needed and preserve references to original evidence. |
| 12 | Multi-agent handoffs | Missing | One bounded investigation and human review fit the current case workflow. |
| 13 | Orchestrator-worker | Missing | The provider job worker is separate from model orchestration. Defer agent fan-out until independent tasks justify it. |
| 14 | State & checkpoints | Partial | Case and event state persist. Stage 4 can save investigation runs and bounded checkpoints if a run needs resumption. |
| 15 | Human in the loop | Implemented | Draft, approval and simulated dispatch are separate. Pending evidence can defer dispatch. |
| 16 | Stop conditions | Partial | Current fixed paths terminate and model outputs are capped. Stage 4 adds a maximum tool count, deadline and explicit abstention outcome. |
| 17 | Error recovery | Partial | Model failures fall back to evidence-only guidance. Stage 4 tests tool timeout, missing evidence and retries within the run budget. |
| 18 | Agent frameworks | Missing | The app uses Python control flow. Consider LangGraph only if durable graph execution justifies the dependency. |
| 19 | A2A protocol | Missing | Defer inter-agent communication until a second independently deployed agent has a defined role. |
| 20 | Computer use | Missing | Playwright tests the browser. The model does not operate it. Existing typed APIs cover the needed workflow. |

Project references · [investigation and approval routes](../service/api/cases.py), [dispatch checks](../service/api/integrations.py).

## 05. Evals

| # | Roadmap subtopic | Status | RefundTrace evidence and next step |
|---:|---|---|---|
| 1 | Golden datasets | Implemented | Stage 1 has 40 development and 20 held-out synthetic cases with pinned hashes. |
| 2 | Error analysis | Implemented | The baseline grouped retrieval misses and unexpected drafts. Repeat after major changes. |
| 3 | LLM as a judge | Missing | Stage 6 can compare a calibrated judge with human labels as a secondary check for claim support. |
| 4 | Pairwise comparison | Missing | Stage 6 compares blinded old/new outputs on the same cases using the same rubric. |
| 5 | Rubric scoring | Partial | Current checks cover required passages, ledger values and draft eligibility. Add a claim-level rubric. |
| 6 | Faithfulness | Partial | The benchmark checks citation IDs and policy text integrity. Stage 6 grades whether cited evidence entails the actual claims. |
| 7 | Answer relevance | Partial | Intent and draft eligibility are scored. Stage 6 adds whether the answer resolves the operator’s question. |
| 8 | Context precision | Missing | Stage 3 labels returned excerpts and measures how many are relevant at each cutoff. |
| 9 | Context recall | Implemented | Stage 1 measures how many required policy sections are returned in the top two. |
| 10 | Tool-call accuracy | Missing | Stages 4 and 6 add expected tool choices and valid field values to eval cases. |
| 11 | Trajectory evals | Missing | Stage 6 evaluates full runs, including repeat searches, timeouts, stop decisions and evidence provenance. |
| 12 | Regression suites | Implemented | Existing tests cover approval, access and failure handling. Stage 6 adds newly found AI failure cases. |
| 13 | Evals in CI | Partial | The workflow calls an earlier evaluation script. Stage 6 adds development-set gates and report artifacts. Keep the holdout separate from routine tuning. |
| 14 | Online evals | Missing | After authorized deployment, sample consented and redacted reviewer sessions against a rubric. |
| 15 | A/B tests | Missing | Use paired replay offline now. Online assignment requires actual users and measurement design. |
| 16 | User feedback | Partial | Reviewers can save, reject or approve drafts. Add explicit reason codes or accept/edit/reject feedback for AI quality measurement. |
| 17 | Tracing | Partial | Request IDs and workflow audits exist. Stage 4 records tool, model, retrieval and abstention steps under the same run ID. |
| 18 | Prompt versioning | Missing | Stage 4 records a stable prompt version alongside the model and policy version. |
| 19 | Cost & latency evals | Partial | Stage 1 captured latency for both profiles. Stage 6 adds per-step latency, failure rates and cost where data is available. |
| 20 | Red-team evals | Partial | Stage 1 checks role boundaries and abstention on bypass requests. Stage 5 extends defensive tests to untrusted PDFs and tenant retrieval. |

Project references · [Stage 1 methodology](stage-1-evaluation.md), [case-level baseline](stage-1-baseline.json), [baseline runner](../scripts/investigation_baseline.py).

## 06. AI System Design

| # | Roadmap subtopic | Status | RefundTrace evidence and next step |
|---:|---|---|---|
| 1 | Model routing | Partial | Configuration selects local or optional hosted paths. Stage 4 can route straightforward cases to deterministic checks and use a model only when needed. |
| 2 | Fallbacks | Implemented | Retrieval falls back to TF-IDF and investigations return evidence-only findings if generation fails. |
| 3 | Semantic caching | Missing | Existing caches store embeddings and model instances. Prefer caching reusable policy retrieval over caching changing case decisions. |
| 4 | Prefix caching | Missing | Benchmark provider prefix caching only if prompt reuse and traffic justify it. |
| 5 | Token budgets | Partial | Embeddings are truncated and hosted output is capped. Stage 4 sets a full run budget. Stage 5 adds tenant request or token quotas. |
| 6 | Streaming responses | Partial | The workspace streams case updates over SSE. Stage 4 can add investigation progress events. Token streaming remains separate. |
| 7 | Time to first token | Missing | Stage 6 can measure time to first useful result or progress event. Measure TTFT only with token streaming enabled. |
| 8 | Throughput vs latency | Partial | Queue load and single-request AI latency were measured separately. Stage 6 adds concurrent investigation measurements. |
| 9 | LLM gateway | Partial | Local and hosted adapters exist. Consolidate policy around provider choice, budgets and usage if additional backends warrant a gateway. |
| 10 | Provider rate limits | Missing | Timeouts exist. Stage 5 adds handling for provider 429s, including bounded fallback and rate-budget visibility. |
| 11 | Batch inference | Missing | Stage 2 can batch document embeddings in bounded groups and report indexing speed. |
| 12 | Async pipelines | Partial | Provider events run asynchronously. Stage 2 should separate PDF processing from the upload request. |
| 13 | Multi-tenancy | Implemented | PostgreSQL row-level policies and tenant-scoped roles protect cases. Stage 3 extends isolation to the policy corpus. |
| 14 | RAG vs fine-tuning | Concept | Demonstrate policy updates through versioned retrieval. Explain when recurring behavior errors could justify tuning. |
| 15 | Context management | Partial | Selected sources enter the model prompt. Stage 4 controls ordering, amount and provenance under an explicit input budget. |
| 16 | Queue-based agents | Missing | Defer worker-based investigation runs unless deadlines or scheduling measurements call for it. |
| 17 | Idempotent tools | Partial | Approval and event intake are idempotent. Stage 4 read-only tools should be safe to repeat and bound to the same case revision. |
| 18 | Observability | Partial | Existing logs, health checks and audit history cover the app. Stages 4 and 6 add per-step investigation telemetry. |
| 19 | Cost per request | Partial | Local token counters and zero provider fees are reported. Stage 6 distinguishes hosted billed usage from measured local compute. |
| 20 | Cost optimization | Partial | Small quantized models and cached embeddings reduce model work. Stage 6 compares model calls, latency and quality before selecting additional changes. |

Project references · [local model telemetry](../service/local_models.py), [application logging and health](../service/api/app.py).

## 07. AI Security

| # | Roadmap subtopic | Status | RefundTrace evidence and next step |
|---:|---|---|---|
| 1 | Prompt injection | Partial | Draft selection is constrained. Stage 5 verifies that untrusted ticket language cannot authorize tools or bypass review. |
| 2 | Indirect injection | Missing | Stage 5 checks that imported policy text is treated as data and cannot grant privileges or change investigation instructions. |
| 3 | Jailbreaks | Partial | Allowed outputs and lack of model write tools limit impact. Add defensive regression cases for requests that exceed the assistant’s authority. |
| 4 | OWASP LLM Top 10 | Missing | In Stage 5 map the AI threat model, controls and tests to the applicable OWASP categories. |
| 5 | Input guardrails | Partial | Typed requests and payload validation exist. Stage 2 adds file validation and Stage 4 validates tool arguments and scope. |
| 6 | Output validation | Implemented | Hosted JSON, allowed drafts and citation IDs are checked. Add the Stage 4 typed finding schema and unsupported-claim checks. |
| 7 | PII redaction | Missing | Stage 5 masks sensitive fields in external model requests and diagnostic traces. |
| 8 | Data leakage | Partial | Tenant-isolation tests and payload-free request logs cover existing paths. Stage 5 tests evidence, citations and model context across tenants. |
| 9 | Least-privilege tools | Partial | The assistant has no write tools. Stage 4 uses only authorized reads tied to the requesting tenant and case. |
| 10 | Tool sandboxing | Missing | The planned tools are allowlisted server functions. A code-execution sandbox is outside the pilot's scope. |
| 11 | Secrets management | Partial | Connector secrets use local configuration and the bundle excludes them. Use managed storage and rotation when cloud scope is authorized. |
| 12 | Agent authorization | Partial | The API checks caller roles. Stage 4 propagates those permissions to each tool and tests them separately. |
| 13 | Human approval | Implemented | A distinct approval step verifies evidence, policy, destination and draft revision before dispatch. |
| 14 | RAG access control | Partial | Case evidence has tenant controls. Stage 3 applies tenant and publication filters to stored documents and every citation lookup. |
| 15 | MCP server trust | Missing | Define connector trust and credential boundaries before adopting any third-party MCP tool. |
| 16 | Data poisoning | Missing | Stage 2 adds checksums and publishing provenance. Stage 5 checks that unapproved documents remain excluded and supports reverting a bad version. |
| 17 | Content moderation | Missing | Add only if supported by the intended ticket content and risk requirements. The immediate need is scope and evidence validation. |
| 18 | Audit logs | Implemented | Case and admin actions are audited. Add document approvals, retrieval versions and tool execution metadata. |
| 19 | Abuse rate limits | Partial | Login throttling exists. Stage 5 adds upload and AI quotas with tenant isolation. |
| 20 | Red teaming | Partial | Existing defensive tests cover role, tenant and approval boundaries. Stage 5 adds an AI-specific defensive evaluation matrix against synthetic inputs. |

Project references · [authentication and rate limits](../service/auth.py), [tenant and case access checks](stage-1-evaluation.md), [approval acceptance](acceptance-recheck.md).

## 08. Deployment

| # | Roadmap subtopic | Status | RefundTrace evidence and next step |
|---:|---|---|---|
| 1 | API vs self-hosting | Partial | Local CPU inference is verified. The hosted OpenAI adapter is configured in code and awaits live verification. |
| 2 | vLLM | Missing | The project uses ONNX Runtime. Compare vLLM only if serving volume and available hardware justify it. |
| 3 | Continuous batching | Missing | The local selector serializes model execution. Revisit after measuring concurrent load. |
| 4 | PagedAttention | Concept | This is an interview topic when discussing vLLM and GPU serving. |
| 5 | INT8 / 4-bit quant | Partial | Current ONNX models use quantized artifacts. There is no project-level precision or memory comparison. |
| 6 | Local models (GGUF) | Partial | Local inference works with ONNX. GGUF, llama.cpp and Ollama are outside the current runtime. |
| 7 | GPU memory | Concept | The release uses CPU. Measure GPU memory only if we add a GPU serving experiment. |
| 8 | GPU vs API cost | Missing | Stage 6 captures the existing CPU baseline. Add GPU versus API break-even only with comparable usage and prices. |
| 9 | Autoscaling | Missing | Defer until deployment scope and throughput requirements are defined. |
| 10 | Cold starts | Implemented | Models warm up before readiness. Stage 6 measures cold and warm paths separately. |
| 11 | Serverless inference | Missing | Defer until model load, volume and deployment cost warrant a serverless test. |
| 12 | Speculative decoding | Missing | The local model selects one token. This optimization becomes relevant for a longer generation workload. |
| 13 | Model versioning | Partial | Model artifact revisions and checksums are pinned. Stage 4 attaches artifact and prompt versions to each investigation trace. |
| 14 | Canary releases | Missing | Local rollback works. A traffic-split canary requires a rollout environment and acceptance criteria. |
| 15 | Shadow traffic | Missing | Stage 6 compares configurations on recorded synthetic inputs. Live shadow mode needs authorized traffic and privacy controls. |
| 16 | Drift monitoring | Missing | Stage 6 can report shifts in intent, retrieval and abstention rates across replay batches. Online drift detection is later work. |
| 17 | Latency SLOs | Partial | Current tests record latency. Stage 6 sets an investigation p95 target using the Stage 1 baseline and measures it under repeatable load. |
| 18 | Multi-region | Missing | The local deployment and AWS demo preparation use a single host. Defer cross-region recovery. |
| 19 | Fallback providers | Partial | Local and hosted adapters exist with evidence-only fallback. Cross-provider failover is unverified and outside the current local deployment. |
| 20 | Cost dashboards | Missing | Stage 6 can expose a small usage summary by profile and tenant. Billed costs are meaningful only with measured paid usage. |

Project references · [model installer](../scripts/fetch_models.py), [release and recovery checks](phase-6.md), [local acceptance](acceptance-recheck.md).
