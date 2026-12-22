# Phases 1–4 acceptance audit

Updated against the actual implementation on 2026-12-17. A local simulator, an adapter that awaits credentials, and a live provider connection are separate statuses.

| Phase item | Status | Evidence / remaining step |
|---|---|---|
| Product scope, user journeys, architecture, data model, stack, repository setup | Implemented | `docs/product.md`, `docs/architecture.md`, `db/`, `README.md` |
| Visual direction and standards | Partial | Public landing and operational workspace exist. A reusable component system and full visual QA remain in Phase 5. |
| FastAPI, PostgreSQL migrations, auth, tenant access, APIs, reconciliation, worker, audit | Implemented for local pilot | `service/`, `db/`, 30+ automated tests |
| Stripe sandbox API adapter | Implemented, credentials required | `/v1/webhooks/stripe` verifies genuine Stripe signatures and retrieves refund snapshots with `sk_test_` API credentials. Configure both Stripe secrets and metadata. No credentials are present in this checkout, so live sandbox delivery has not been verified. |
| Synthetic signed payment webhook | Implemented and tested | `/v1/webhooks/stripe-test` uses the local test secret. |
| Zendesk follow-up adapter | Implemented, credentials required | Uses Zendesk ticket lookup by external ID and creates a private follow-up. Unknown results can be reconciled. No Zendesk credentials are present, so remote delivery has not been verified. |
| Helpdesk simulator | Implemented and tested | `/v1/simulator/helpdesk/dispatch` completes queued approvals locally when Zendesk is not configured. |
| Signed events, worker, duplicate handling, retry, SSE, approval | Implemented and tested locally | Webhook inbox, worker and `/v1/stream`; the workspace consumes SSE and refreshes the selected case. |
| Intent model | Implemented as baseline | TF-IDF and logistic regression train on 40 synthetic examples. Four-fold macro F1 is 0.6698, below the keyword baseline at 0.7196. It cannot make decisions. |
| Transformer embeddings | Implemented as optional provider integration | OpenAI `text-embedding-3-small` is used if configured. Local TF-IDF retrieval remains the offline fallback. No API key is present, so the live embedding path is not yet verified. |
| LLM integration | Implemented as optional provider integration | OpenAI Responses API generates a bounded, citation-checked finding and draft when configured. Defaults to safe extractive guidance without a key. No API key is present, so live generation is not yet verified. |
| RAG and policy intelligence | Implemented at prototype scope | Policy excerpts are cited; 12 synthetic retrieval queries currently score 1.0 recall@1. Tenant-managed policy authoring/versioning is still absent. |
| AI investigation | Implemented as bounded read-only endpoint | Reads the caller-authorized case, attempts, messages, and retrieved policy. It has no write tools and requires human review. |
| Evidence-backed recommendations and evaluation | Implemented at prototype scope | Case and policy source IDs are returned; synthetic intent and retrieval evaluation is reproducible. |
| Model latency, resource footprint and cost controls | Partial | Explicit invocation, small embedding model, cached policy vectors, 18-second timeout and 300-token output cap. A real cost/latency benchmark requires a configured provider key. |

## Required local provider configuration

Copy only the values you use from `.env.example` into the ignored `.env` file. Never commit or paste provider secrets into source code. Stripe needs a test secret key and webhook signing secret. Zendesk needs a test account subdomain, agent email, and API token. The OpenAI-backed embedding and generation paths need an API key. Restart the API after configuring values.

**Honest release status:** these adapters and local fallbacks are implemented. Live external provider success cannot be certified until test credentials are configured and a sandbox round trip is run.
