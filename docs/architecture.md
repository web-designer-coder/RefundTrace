# RefundTrace | System decisions

## Working boundary at Phase 1

The Next.js server fetches one fixed, read-only FastAPI resource at /v1/preview/0482. FastAPI validates a local JSON example. The browser switches between five predefined expectations. No database, agent, webhook, authentication or helpdesk call runs in this preview. /healthz tests the preview process alone.

## Release architecture

```mermaid
flowchart LR
  Stripe[Stripe test] -->|signed event| API[FastAPI]
  Desk[Test helpdesk] -->|ticket event| API
  UI[Next.js workspace] -->|session and revision| API
  API -->|inbox and reads| DB[(PostgreSQL)]
  DB -->|leased jobs| Worker[Python worker]
  Worker -->|fresh facts| Stripe
  Worker -->|scoped read tools| AI[Router, policy retrieval and draft]
  Worker -->|case revision, audit and outbox| DB
  DB -->|committed changes| API
  API -->|SSE revision| UI
  Worker -->|approved internal write| Desk
```

**Keep the core together.** One modular Python API and a database-backed worker thread use the same state transitions. PostgreSQL holds facts, pending work and audit history. The six policy passages fit in memory. Local inference blends MiniLM with TF-IDF and uses a quantized Qwen model to select one reviewed draft. The lightweight release uses lexical retrieval unless local models are enabled. This avoids another broker in a small deployment. Revisit if job polling competes with case reads.

**Use one-way notifications.** Browser commands use ordinary HTTP. Server-sent events carry a case ID and revision scoped to the active session. Refetch on change, resume from a durable cursor, reconcile on reconnect and fall back to polling. Reject stale edits and show an explicit conflict. Preserve local draft text until the reviewer resolves it.

**Separate payment facts from language.** Calculate exposure in integer minor units for one currency per obligation. Count distinct, authoritative successful attempts once. Under conflicting, mixed-currency or excessive coverage, pause for a person. The model can quote, route, retrieve and draft. It has no payment or write tools.

## Database design

[Executable draft](../db/schema.sql) targets a fresh PostgreSQL database. PGlite exercises the DDL in memory. The same suite runs in a temporary schema on the local PostgreSQL 17 server. Phase 2 will convert the reviewed design into versioned migrations and test them before any application writes.

```mermaid
erDiagram
  TENANT ||--o{ MEMBERSHIP : grants
  TENANT ||--o{ MERCHANT_ORDER : owns
  TENANT ||--o{ INBOX : receives
  MERCHANT_ORDER ||--o{ TICKET : identifies
  TICKET ||--o{ MESSAGE : includes
  MERCHANT_ORDER ||--o{ OBLIGATION : owes
  OBLIGATION ||--o{ ATTEMPT : tracks
  TICKET ||--o{ INVESTIGATION : explains
  OBLIGATION ||--o{ INVESTIGATION : concerns
  INVESTIGATION ||--o{ AUDIT_ENTRY : records
  INVESTIGATION ||--o{ APPROVAL : versions
  MEMBERSHIP ||--o{ APPROVAL : signs
  APPROVAL ||--o| OUTBOX : dispatches
```

- Scope identifiers by tenant. A ticket and an obligation must reference the same order for an investigation. A connector identifies one connected provider account. Derive it from verified configuration. Never trust a tenant in a received payload.
- Store event occurrence and receipt separately. Claim work in a short transaction, call external providers outside the lock and compare revisions on commit. Add worker lease, failure and backoff fields during Phase 3.
- Store the approved actor, target, draft digest, evidence revision and policy version. Every edit to material evidence increments the case revision. Unique keys protect local insertion. They cannot guarantee exactly one remote effect.
- Composite foreign keys protect integrity. They do not grant read access. Phase 2 must enforce membership on every resource and stream, restrict database roles, apply row-level controls and make audit entries append-only for the application role. Add policy versions, embeddings and model traces when needed.

## State and API contracts

```text
investigating -> review -> approved -> dispatching -> linked
investigating or review -> hold | superseded | escalated
approved -> review or hold if the evidence changes
dispatching -> unknown -> linked or manual reconciliation
```

| Planned operation | Contract |
|---|---|
| POST /v1/webhooks/stripe | Verify raw signature and account, deduplicate and acknowledge after durable commit. |
| GET /v1/cases and GET /v1/cases/{id} | Scope by membership, filter and paginate. Return evidence references, revision and permitted actions. |
| GET /v1/stream | Authorized reconnectable event stream. Send identifiers only. |
| PATCH /v1/cases/{id}/draft | Require the previous revision. Return a conflict on a stale edit. |
| POST /v1/cases/{id}/approve | Require approver role, revision, digest, policy version, target and idempotency key. Return the existing outcome on a matching retry. |
| GET /v1/cases/{id}/history | Retrieve redacted chronology and action references for authorized reviewers. |

## Failure boundaries and operating targets

A lost webhook needs periodic reconciliation. A delayed success cannot overwrite a newer verified failure by arrival order alone. Unknown remote writes pause until the correlation ID can be reconciled. Cache and search keys include tenant and current access. The public demo must have separate data and no access to private connector credentials.

Start with 10 reviewers and five events per second for ten minutes. Aim for p95 under three seconds from durable receipt to case visibility with a healthy provider, and 500 ms for case reads. Report drafting latency separately. These are proposed budgets, not benchmarks already met.

Provider references for Phase 3 include [asynchronous test refunds](https://docs.stripe.com/testing#refunds), [webhooks](https://docs.stripe.com/webhooks) and [linked follow-ups](https://developer.zendesk.com/documentation/ticketing/managing-tickets/creating-and-updating-tickets/).
