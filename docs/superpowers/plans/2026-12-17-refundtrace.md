# RefundTrace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal** — Deliver an authenticated refund investigation system that finds late failures, shows the original promise, recommends a correction and records one approved test follow-up.

**Architecture** — The browser reads versioned cases from a single API. A worker reconciles provider events against stored evidence, then updates connected reviewers. Payment decisions stay in code and the model supports interpretation and drafting.

**Tech stack** — Python, FastAPI, PostgreSQL, pgvector, Next.js, TypeScript, scikit-learn, PyTorch, pytest, Playwright, Docker, GitHub Actions and AWS.

## Global constraints

- Start from the browser-only prototype in RefundTrace/. Keep index.html, dashboard.html and Project-Brief.html intact as references. Reuse the brand, typography, visual concepts, case 0482 and the BANKING77 analysis. Replace in-memory state with a server-owned case history. All paths below are relative to RefundTrace/.
- Separate cinematic marketing from the operational workspace. Use Blueprint Reveal and Exploded View on the marketing page only. Provide motion-free and keyboard alternatives.
- Keep examples synthetic. Limit integration writes to a test workspace. Never issue a refund, notify real customers or expose an unreviewed draft externally.
- Treat the stages as a sequence of independently checked outcomes. Turn each stage into small test-first changes when that stage starts. No deployment, connector setup or product implementation is implied by this planning document.
- Allow about 414 focused hours as a first estimate for a solo learner. At 10–15 hours a week that is roughly 28–42 weeks before contingency. Re-estimate after Stage 4. Provider access, cloud setup and time spent learning can extend the schedule.

## Release sequence

| Build stages | Milestone | Estimated hours |
| --- | --- | ---: |
| 01–04 | Prove the refund case | 46 |
| 05–09 | Connect live events | 80 |
| 10–13 | Ship both interfaces | 76 |
| 14–18 | Train the ticket router | 74 |
| 19–21 | Build the investigation assistant | 60 |
| 22–26 | Release and measure | 78 |

The original study stage numbers refer to the AI Engineer and FDE YouTube Roadmap. We move the API, events and first working interface ahead of model training so the rules baseline can be measured.

## Start here — First session · 90 minutes

**00–15 min · Inspect the old demo** — Open ticket 0482 in the existing dashboard. Replay the failure twice. Approve once and reload. Record what disappears. This is the behaviour the first backend milestones must replace.

**15–35 min · Draw the handoff** — Sketch customer → support rep → payments specialist → approver. Ask who owns a delayed failure, which screen shows it first, and what existing alert already solves. If no operator is available, mark the answers as assumptions.

**35–60 min · Record one case** — Use the sample below as the starting fixture. Preserve the exact support quote. Prepare three copies with a duplicate delivery, a successful linked replacement and an unavailable provider. Never use a real customer transcript.

**60–90 min · Agree on outcomes** — Write one expected decision per case. Count how many times the rep switches tools and how long a correct decision takes. Review with a peer. Stage 1 ends only when the decision is reproducible.

```json
{
  "tenant": "demo_01",
  "account": "acct_11",
  "ticket": "0482",
  "order": "ORD-8231",
  "obligation": "obl_07",
  "amount_minor": 240000,
  "currency": "INR",
  "events": [
    {
      "at": "2026-12-01T09:12:00Z",
      "id": "evt_71",
      "attempt": "a1",
      "state": "provider_succeeded"
    },
    {
      "at": "2026-12-01T09:18:00Z",
      "id": "msg_09",
      "state": "ticket_closed",
      "quote": "Your ₹2,400 refund went through."
    },
    {
      "at": "2026-12-02T14:06:00Z",
      "id": "evt_72",
      "attempt": "a1",
      "state": "provider_failed"
    }
  ]
}
```

## Visual direction — A payment trail you can follow

**An original interaction** — Carry the same reference, 0482, through both surfaces. On the site it is engraved on a floating card. In the console it anchors the timeline. Selecting an event connects its ID, the exact earlier sentence and the proposed correction.

**Marketing · midnight studio** — Use a deep ink canvas with a technical grid that fades away behind type. Build the card, chip and ticket as original layered vectors. Let the cursor reveal the payment evidence, then separate the layers on scroll. Keep the final transition a direct cut to the same case.

**Operations · quiet daylight** — Use an off-white surface, navy text, cobalt actions, one amber exception marker and teal for verified outcomes. Use an icon and text alongside every status. Keep motion out of the decision path. Show the evidence and editable draft together on desktop.

**Type, rhythm and restraint** — Use the existing Geist and Geist Mono assets. Target 64–80 px hero text on desktop, 36–44 px on phones, 15–16 px body and 13 px IDs. Use an 8 px spacing rhythm and tabular figures. Replace decorative card grids, glowing orbs, invented customer logos and vague AI slogans with one real case.

**Design reviews** — Sketch the narrow and wide layouts during Stage 1. Test a working queue in Stage 9. Review the finished queue and landing page at Stages 12–13. Check visible focus, screen-reader labels, 200% zoom, contrast, no horizontal overflow, reduced motion and real-device interaction before release.

Midnight #08172E · Signal #54DCFF · Cobalt #204FCE · Porcelain #F3F6FA · Ember #A64014 · Jade #08745E

## Architecture — One case, one authoritative history

**System boundary** — Next.js and TypeScript render the two interfaces. A modular FastAPI service owns business decisions. PostgreSQL stores cases, durable jobs, audit records and policy vectors. A separate Python worker polls the same database. Start without additional queues or microservices.

**Two ways in** — A support message starts classification. A verified payment change starts reconciliation even if nobody sends another message. Both paths join through the merchant, account, order and refund obligation. No fuzzy name or amount match can authorize a write.

**Real-time delivery** — Signed event → durable inbox → worker refresh → transaction commits a new case revision → authorized server-sent event → browser refetches the case. Persist a cursor, retry missed updates and poll on stream failure. Reconciliation catches webhooks that never arrived.

**Case lifecycle** — New → Investigating → Needs review → Approved → Dispatching → Linked. Branches include On hold, Superseded, Escalated and Unknown outcome. Follow-up created is different from customer reimbursed. Never claim an account was credited based only on provider acceptance.

**API contracts** — POST /v1/webhooks/stripe receives signed events. GET /v1/cases and GET /v1/cases/{id} return scoped facts. GET /v1/events streams revisions. PATCH /v1/cases/{id}/draft checks the prior version. POST /v1/cases/{id}/approve requires the exact draft, evidence revision and an idempotency key.

**Write boundary** — Read-only AI tools may inspect authorized evidence. The server checks role and current facts before sending one approved internal follow-up to a test helpdesk. If a remote write may have succeeded, reconcile by correlation ID before another attempt. Never let the model issue a payment.

**Connector dependencies** — Begin with local test doubles. Before Stage 8 arrange Stripe test access and a webhook endpoint. Before Stage 11 arrange an isolated Zendesk workspace. Before Stages 18 and 23 select an approved model provider and cloud spending limit. A passing mock does not prove a live integration.

**Reference documents** — Verify the target provider contracts when the integrations are built. Use Stripe’s asynchronous testing guide and webhook guidance, and Zendesk’s linked follow-up API. Keep documentation versions alongside the connector tests.

[Stripe refund tests](https://docs.stripe.com/testing#refunds) · [Webhooks](https://docs.stripe.com/webhooks) · [Zendesk tickets](https://developer.zendesk.com/documentation/ticketing/managing-tickets/creating-and-updating-tickets/)

## Release criteria — What counts as finished

**Definition of done per stage** — Work in order. First write the failure or expected outcome, reproduce it, make the smallest working change, run its checks and save the evidence in reports/stage-NN.md. Include the command or demo steps, result, limitation and commit reference. Keep the stage open if its final proof fails.

**Proposed performance budgets** — Start with 10 simultaneous reviewers and a replay of 5 events per second for 10 minutes in staging. Target p95 under 3 seconds from accepted webhook to visible case change with a healthy test provider, and under 500 ms for case reads. Measure AI draft time separately. Revisit these estimates after the pilot.

**Proposed visual budgets** — Aim for a usable first view within 2.5 seconds on the agreed mobile test profile, no layout jump as fonts load, and no animation dependency for completing a task. Record measurements at the same viewport, network profile and build revision.

**Release blockers** — Any observed cross-tenant leak, unauthorized write, stale approval sent, duplicate follow-up, unsupported refund claim or lost accepted event blocks promotion. A small passing sample provides evidence only for tested scenarios.

**Production boundary** — V1 is a deployed, production-shaped sandbox with real provider test events, a persistent database, authenticated review, evaluated AI and a test helpdesk write. Public demo data is synthetic. Moving customer money, contacting real customers and unrestricted live rollout are outside this scope.

**Live pilot path** — For a real merchant, obtain the necessary data and workflow permissions, retention agreement, named incident owner and acceptance sign-off. Start read-only, then allow an approved internal action for a narrow group. Pause on an access failure, missed case or unexpected write and reconcile before resuming.

**Keep the two stories separate** — For an FDE conversation, show the discovery notes, connector failure and user feedback. For an AI engineering conversation, show the held-out evaluation, model choice, baseline comparison and the cost of a wrong decision. Report the source of every result.



## Acceptance examples

| Case | Input | Expected result |
| --- | --- | --- |
| Later failure | The previous reply confirmed success. | One review with the quote and latest failure. Zero outgoing messages. |
| Duplicate event | Deliver evt_72 three more times. | One open review. No duplicate follow-up. |
| Replacement | A linked second attempt succeeds for ₹2,400 before approval. | Block the old draft and refresh the evidence. |
| Partial replacement | Only ₹900 is covered. | Keep ₹1,500 under review. Do not mark it resolved. |
| Wrong tenant | Another merchant uses the same order number. | No record, snippet or event crosses accounts. |
| Provider outage | Current status lookup times out. | Show last verified time, block approval and allow a bounded retry. |
| Lost response | The helpdesk created the record before the timeout. | Find the same remote ID or hold for a person. No blind retry. |
| Ambiguous language | Support said only that eligibility would be checked. | Investigate the failure without inventing a broken promise. |

## Work breakdown

### Phase 1 · Prove the refund case

#### 01 · Define the incident

Agree on who is affected, who owns the next step and how we will know the tool helped.

Study stages 1 · 6 h estimate

**Planned files** — `docs/brief.md`, `fixtures/0482.json`, `docs/decisions.md`

- [ ] Walk through one closed ticket with a support rep or peer. Record who noticed the problem, which screens they checked and how long it took. Label a peer exercise as simulated.
- [ ] Write the one-page scope for support, payments operations and the approver. Define the manual baseline, access boundaries and the action each role may take.
- [ ] Write case 0482 in plain JSON. Give the closed ticket, prior promise, provider event and replacement separate IDs. Write expected outcomes before writing any code.
- [ ] **Proof** — A second person can predict the right action for a late failure, a duplicate, a replacement and an outage from the brief alone.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-01.md`. Review and commit the scoped changes.

#### 02 · Replay a refund in Python

Run one investigation from a terminal, beginning with files you can read by hand.

Study stages 2 · 10 h estimate

**Planned files** — `pyproject.toml`, `service/cli.py`, `fixtures/orders.csv`, `fixtures/tickets.json`, `README.md`

- [ ] Set up Git, an isolated Python environment, pinned dependencies, ignored secrets and a local run guide. Keep the current website as a reference.
- [ ] Load ten fictional orders and conversations. Extract candidate order IDs with regex and validate against trusted merchant and account references.
- [ ] Print a chronological timeline, the exact original promise, missing evidence and one recommended action. Use a fixed template.
- [ ] **Proof** — Run python -m service.cli fixtures/0482.json on a fresh checkout. A missing or ambiguous ID produces a review reason and never selects the nearest amount.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-02.md`. Review and commit the scoped changes.

#### 03 · Make the rules trustworthy

Resolve payment facts independently of language models.

Study stages 3 · 14 h estimate

**Planned files** — `service/domain/refunds.py`, `tests/test_refunds.py`, `.github/workflows/checks.yml`

- [ ] Model each refund obligation and its linked attempts. Store integer minor units and currency. Separate recorded, pending, failed and confirmed replacement outcomes.
- [ ] Use keyed lookups, duplicate checks and a priority queue with stable ties. Ignore stale deliveries when newer authoritative evidence exists. Send contradictions to review.
- [ ] Write parameterized tests for repeated events, partial amounts, two orders of the same value, a currency mismatch and a late replacement. Run them in CI.
- [ ] **Proof** — Reorder and duplicate the same valid events. The final case and unresolved amount stay correct. An unrelated replacement never cancels this case.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-03.md`. Review and commit the scoped changes.

#### 04 · Persist the evidence

Keep the same investigation after a reload or process restart.

Study stages 4 · 16 h estimate

**Planned files** — `compose.yaml`, `service/db/models.py`, `migrations/`, `tests/test_storage.py`

- [ ] Start PostgreSQL locally. Model tenants, memberships, orders, tickets, messages, obligations, attempts, provider events, cases and an append-only audit history.
- [ ] Use tenant-scoped keys and constraints. Record provider time, arrival time, raw reference and normalized state. Reject invalid rows with an import report.
- [ ] Load the CLI fixtures twice. Inspect a query for closed tickets with later failures and measure the effect of an index. Practise a migration rollback.
- [ ] **Proof** — Restart the database and service. Compare IDs, totals by currency and audit records with the originals. The second import adds no duplicate event.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-04.md`. Review and commit the scoped changes.

### Phase 2 · Connect live events

#### 05 · Serve the case API

Give the browser and CLI a common source of truth.

Study stages 11 · 14 h estimate

**Planned files** — `service/api/main.py`, `service/api/cases.py`, `contracts/openapi.json`, `tests/test_cases_api.py`

- [ ] Create a FastAPI app with Pydantic schemas, request IDs, pagination, readiness checks and consistent errors. Keep it local until identity is enforced.
- [ ] Read cases and timelines from the database. Add assignment, notes and draft edits with revision checks. Keep the CLI and API on the same rules.
- [ ] Generate an API contract. Exercise normal, malformed, unknown and stale requests through integration tests with a disposable database.
- [ ] **Proof** — Two clients read the same case. The first edit persists. The second client sees a version conflict and can fetch the newer draft.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-05.md`. Review and commit the scoped changes.

#### 06 · Enforce workspace access

Give each operator their own identity and enforce ownership on the server.

Study stages 11, 12, 21 · 16 h estimate

**Planned files** — `service/auth.py`, `service/db/access.py`, `tests/test_permissions.py`

- [ ] Use OIDC sign-in and a server-managed session. Seed two fictional merchants and separate reviewer, approver and administrator roles. Document the permission matrix.
- [ ] Scope every query, export, subscription and audit read by trusted membership. Require CSRF protection on cookie-authenticated writes and expire sessions.
- [ ] Test direct URL access, altered case IDs, logout, role removal and access to another merchant. Apply the same checks to later features.
- [ ] **Proof** — A reviewer can edit but cannot approve. A second merchant cannot discover a case by ID. Revoking membership blocks the next read and closes the event stream once connected.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-06.md`. Review and commit the scoped changes.

#### 07 · Process events durably

Ensure a payment change survives worker failures and repeat deliveries.

Study stages 14 · 18 h estimate

**Planned files** — `service/events/inbox.py`, `service/worker.py`, `service/events/outbox.py`, `tests/test_recovery.py`

- [ ] Define provider adapters. Write verified input and durable work in a single PostgreSQL transaction. Deduplicate by tenant, connector and provider event ID.
- [ ] Claim jobs with leases. Recompute the case against a current provider snapshot. Save the revision, audit entry and outbound task together.
- [ ] Add retry limits, backoff, a failed-job queue and scheduled reconciliation for missing events. Keep provider calls outside long database locks.
- [ ] **Proof** — Stop the worker before and after committing a job. Restart it and replay the input. Show one case, one logical transition and a recoverable failed job.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-07.md`. Review and commit the scoped changes.

#### 08 · Connect Stripe test mode

Trigger a real provider event with test payments and no live funds.

Study stages 12 · 16 h estimate

**Planned files** — `service/connectors/stripe.py`, `tests/contracts/test_stripe.py`, `docs/stripe-sandbox.md`

- [ ] Configure test credentials and a webhook endpoint. Verify signatures over the raw request, map the provider account to a tenant and acknowledge only after durable receipt.
- [ ] Use an asynchronous refund test scenario. Capture sanitized fixtures for success followed by failure. Compare the event with the current refund object.
- [ ] Test invalid signatures, duplicate and out-of-order deliveries, missing events, rate limits and a provider timeout. Quarantine unsupported event shapes.
- [ ] **Proof** — Show a genuine Stripe test event ID linked to the database case, then replay its sanitized fixture offline. A fixture-only run leaves the integration milestone open.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-08.md`. Review and commit the scoped changes.

#### 09 · Watch two browsers update

See a new failure appear without refreshing either browser.

Study stages 13, 14 · 16 h estimate

**Planned files** — `web/app/cases/page.tsx`, `web/lib/events.ts`, `service/api/stream.py`, `web/tests/live.spec.ts`

- [ ] Start Next.js with TypeScript and a typed API client. Put the app and API behind one origin. Render the first plain queue and detail page from server state.
- [ ] Stream a case ID and revision over authenticated server-sent events after commit. Refetch the authorized case. Resume with a cursor and use polling if the stream fails.
- [ ] Show last sync, offline and reconnecting states. Refresh missed changes on reconnect and protect unsaved edits from silent overwrite.
- [ ] **Proof** — With two signed-in windows, deliver a test event. Both update without reload. Disconnect one, change the case, reconnect and verify identical revisions.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-09.md`. Review and commit the scoped changes.

### Phase 3 · Ship both interfaces

#### 10 · Protect the approval

Make it impossible for an ordinary stale click to approve yesterday’s evidence.

Study stages 17 · 16 h estimate

**Planned files** — `service/domain/approval.py`, `service/api/approvals.py`, `tests/test_approval_races.py`

- [ ] Implement claim, edit, reject, escalate and approve actions. Tie approvals to the actor, target, draft digest, policy revision and evidence version.
- [ ] Refresh provider state and authorization before approval and again before dispatch. Use a transactional version check and unique action key. Fail closed on an unavailable provider.
- [ ] Invalidate a pending approval when the draft, replacement or access changes. Keep the prior evidence available in the audit log.
- [ ] **Proof** — Race two approvals and a replacement. At most one action is queued. A changed version blocks dispatch. A later change after dispatch creates a new review.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-10.md`. Review and commit the scoped changes.

#### 11 · Write a linked follow-up

Complete the round trip in an isolated helpdesk.

Study stages 12, 17 · 16 h estimate

**Planned files** — `service/connectors/zendesk.py`, `tests/contracts/test_helpdesk.py`, `docs/helpdesk-sandbox.md`

- [ ] Build the local helpdesk contract first. Map a closed source ticket to its linked follow-up. Configure a separate test workspace with delivery to real customers disabled.
- [ ] Use a stable correlation ID, an outbox worker and an explicit unknown-outcome state. Look for the remote record before retrying a timed-out write.
- [ ] Return the remote ID and link to the dashboard. If remote success cannot be confirmed, pause for manual reconciliation. Test cancellation and access revocation.
- [ ] **Proof** — Create exactly one linked follow-up in the test workspace. Simulate losing the response after creation and recover the same ID. Mark only the mock complete if account access is unavailable.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-11.md`. Review and commit the scoped changes.

#### 12 · Design the review workspace

Let an operator understand a case and make a decision in one workspace.

Study stages 13 · 24 h estimate

**Planned files** — `web/app/cases/[id]/page.tsx`, `web/components/EvidenceRail.tsx`, `web/app/settings/page.tsx`, `web/tests/review.spec.ts`

- [ ] Replace the browser-only queue with search, assigned-to-me, status and age filters, sorting, counts and shareable case URLs. Add integration health and a read-only activity log.
- [ ] Align the prior promise and latest payment evidence on a timeline. Show why an action is blocked. Give the draft an editable review area, source links and explicit confirmation.
- [ ] Build mobile list-to-detail navigation and keyboard controls. Cover loading, empty, disconnected, denied and conflict states. Observe a peer and retest the most confusing interaction.
- [ ] **Proof** — A reviewer completes the case with keyboard alone and on a phone. Reload preserves assignment and draft. Every visible control does real work or explains why it is unavailable.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-12.md`. Review and commit the scoped changes.

#### 13 · Create the signature landing page

Tell the story of one refund, then let a recruiter investigate it.

Study stages 13 · 20 h estimate

**Planned files** — `web/app/page.tsx`, `web/components/Blueprint.tsx`, `web/components/ExplodedView.tsx`, `web/tests/landing.spec.ts`

- [ ] Compose a dark technical illustration around the card, provider event and support ticket. Reuse the original SVG geometry and refine light, depth and labels with real case references.
- [ ] Implement pointer and touch Blueprint Reveal. Separate the layers on scroll for Exploded View. Provide focusable layer controls and a stationary reduced-motion alternative.
- [ ] Connect all three story endings to isolated demo workspaces with expiring synthetic data. Keep public visitors away from real connectors. Include a case study and a brief.
- [ ] **Proof** — At 320, 390, 768, 1024 and 1440 px, each call to action opens the right live demo state. Confirm keyboard access, readable motion-off rendering and no horizontal scroll.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-13.md`. Review and commit the scoped changes.

### Phase 4 · Train the ticket router

#### 14 · Build the data contract

Separate incoming message classification from payment investigation.

Study stages 5, 6 · 14 h estimate

**Planned files** — `ml/prepare.py`, `ml/data_card.md`, `ml/splits.json`, `eval/cases/`

- [ ] Use check_banking77.py for the existing training-file counts. With pandas, audit labels and duplicates. Keep the official test split sealed. Record data sources and permitted uses.
- [ ] Make grouped training and validation splits. Create an independent set of merchant conversations with quoted promises, ambiguous requests and unsupported topics. Exclude later events from routing features.
- [ ] Use NumPy to calculate cosine similarity, label frequencies, response-time percentiles and the trade-off between review effort and missed corrections.
- [ ] **Proof** — Recreate the split from its seed and hashes. Show that related examples stay together. Trace three hand-calculated scores and explain why banking text cannot establish a payment outcome.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-14.md`. Review and commit the scoped changes.

#### 15 · Beat simple baselines

Find out how much routing quality the simplest models can buy.

Study stages 7, 8 · 14 h estimate

**Planned files** — `ml/train_linear.py`, `ml/metrics.py`, `reports/baseline.md`

- [ ] Train majority and TF-IDF logistic regression classifiers on the same 77 intents. Keep the separate binary refund keyword check as a reference only.
- [ ] Measure validation macro F1, missing-refund precision and recall, review volume and inference time. Inspect confusions between requesting and chasing a refund.
- [ ] Pick an abstention threshold on validation data. Document the human workload, error costs, supported intents and the path for low confidence.
- [ ] **Proof** — Reproduce the comparison with one command and show a real mistake. The test split is still untouched. No model score can suppress a verified payment failure.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-15.md`. Review and commit the scoped changes.

#### 16 · Compare neural alternatives

Choose a model on evidence and explain what each extra layer costs.

Study stages 9, 10 · 18 h estimate

**Planned files** — `ml/train_torch.py`, `ml/encode.py`, `ml/model_card.md`, `tests/test_router.py`

- [ ] Train a small PyTorch classifier with fixed seeds. Overfit a tiny batch first, then track training and validation loss and checkpoint reloads.
- [ ] Compare frozen transformer embeddings with the baseline using the same examples and hardware. Inspect long-message truncation and unsupported language.
- [ ] Freeze preprocessing, model, label order and review threshold. Run the official test once and report a distinct merchant-domain result with denominators.
- [ ] **Proof** — Produce one versioned router returning intent, confidence and review flag. Defend the choice using accuracy, latency, footprint and cost, even if the linear model wins.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-16.md`. Review and commit the scoped changes.

#### 17 · Route real incoming tickets

Let support use a model without making payment processing depend on it.

Study stages 10, 20 · 12 h estimate

**Planned files** — `service/routing.py`, `service/connectors/tickets.py`, `web/components/RouteReview.tsx`, `tests/test_router_service.py`

- [ ] Receive authenticated synthetic helpdesk ticket events. Map recognized intents to queues. Store route, confidence, model version, decision and reviewer override.
- [ ] Load the model once per worker. Verify feature and label mapping at startup. Make timeouts, unknown requests and unavailable models visible in a manual queue.
- [ ] Compare offline and API outputs on fixed cases. Log route changes and operator corrections. Keep new provider failures independent of incoming customer messages.
- [ ] **Proof** — A new ticket is routed, corrected and persisted. Turn the model off and verify requests still reach a person and payment changes continue to appear.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-17.md`. Review and commit the scoped changes.

#### 18 · Extract the promise

Identify exactly who said what, when and under which conditions.

Study stages 15 · 16 h estimate

**Planned files** — `service/ai/promises.py`, `service/ai/schemas.py`, `prompts/commitment.md`, `tests/test_promises.py`

- [ ] Define a structured result with speaker, claim type, amount, currency, condition, deadline, message ID and exact quote span. Build a regex and template baseline.
- [ ] Pass minimized approved text to the selected model. Treat messages as data. Validate that every quote appears in the authorized source. Bound latency, tokens and retries.
- [ ] Separate customer requests, conditional statements, confirmed actions and uncertain cases. Highlight the source span and let the reviewer correct it.
- [ ] **Proof** — Compare two nearly identical messages that differ only in speaker or wording. Reject an invented quote. An unavailable model falls back to manual evidence review.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-18.md`. Review and commit the scoped changes.

### Phase 5 · Build the investigation assistant

#### 19 · Retrieve the applicable policy

Let the reviewer verify the rule behind every suggested correction.

Study stages 16 · 18 h estimate

**Planned files** — `service/knowledge/ingest.py`, `service/knowledge/search.py`, `web/app/policies/page.tsx`, `eval/retrieval.jsonl`

- [ ] Add policy upload, version, effective dates, owner, approval, permissions, replacement and removal. Build a small original set of fictional merchant policies.
- [ ] Index approved sections in PostgreSQL with full-text search and pgvector. Apply tenant and access filters before retrieval. Compare keyword, vector and hybrid recall at five.
- [ ] Show the policy at the original promise date and the current rule separately. Link each citation to the exact authorized passage. Block unsupported recommendations.
- [ ] **Proof** — Update, conflict and revoke a policy. The next query respects the change, a stale approval becomes invalid and another tenant never sees a matching passage.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-19.md`. Review and commit the scoped changes.

#### 20 · Assemble the investigation

Build the complete event-to-review workflow with an inspectable explanation.

Study stages 15, 17 · 20 h estimate

**Planned files** — `service/ai/investigate.py`, `service/ai/tools.py`, `web/components/Investigation.tsx`, `tests/test_investigation.py`

- [ ] Give the assistant bounded read tools for authorized orders, refund attempts, messages and policy sections. Validate arguments and results. Limit cost, time and steps.
- [ ] Combine the trusted case decision, verified promise and permitted policy into a short internal finding and a separate suggested reply. Cite evidence beside each claim.
- [ ] Use the existing approval endpoint for any write. Store the run trace, stop reason, model and prompt version. Let a reviewer revise, reject or switch to the manual path.
- [ ] **Proof** — Replay case 0482 end to end. The failed, replaced and unavailable outcomes differ correctly. A hostile sentence inside a ticket cannot trigger a write or override the rules.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-20.md`. Review and commit the scoped changes.

#### 21 · Prove value and improve safely

Measure whether AI earns its place in the workflow.

Study stages 18, 19, 20 · 22 h estimate

**Planned files** — `eval/run.py`, `eval/rubric.md`, `reports/release.md`, `ml/registry.py`

- [ ] Label 40 base case families with a second reviewer. Use 24 for development and lock 16 for evaluation. Make two variants per family and run each three times.
- [ ] Compare rules, a one-time assistant, an event-driven assistant and the full controlled workflow. Judge allowed actions, final records, citation support, review time, latency and cost.
- [ ] Fix the observed cause. Try tuning only for repeated model errors with permitted labels. Version artifacts and restore the prior model if quality regresses. Reserve new cases after changes.
- [ ] **Proof** — Publish 96 held-out runs per version across 16 independent families. Report mistakes and uncertainty. A duplicate action, unauthorized disclosure or fabricated completion claim blocks promotion.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-21.md`. Review and commit the scoped changes.

### Phase 6 · Release and measure

#### 22 · Harden the release

Prove access, deletion and recovery boundaries before exposing a deployment.

Study stages 21 · 16 h estimate

**Planned files** — `docs/threat-model.md`, `service/audit.py`, `tests/security/`, `docs/data-retention.md`

- [ ] Review each trust boundary. Minimize identifiers and define deletion, retention, redaction, secret rotation and audit access. Rate-limit public demos separately.
- [ ] Test tenant isolation across database queries, retrieval, caches, event streams, job retries and exports. Check revoked users and document access. Keep provider secrets server-side.
- [ ] Scan repository history and build outputs for secrets. Check dependencies, permission changes and backups. Repeat approval tests with the model unavailable.
- [ ] **Proof** — Save an access matrix and negative test report. Demonstrate expiring a demo workspace and verifying that its sessions, search results and pending actions cannot be reused.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-22.md`. Review and commit the scoped changes.

#### 23 · Deploy staging and the public demo

Make a clean release repeatable, reversible and affordable.

Study stages 22 · 22 h estimate

**Planned files** — `Dockerfile`, `web/Dockerfile`, `compose.yaml`, `infra/`, `.github/workflows/release.yml`

- [ ] Package non-root API, worker and web images. Run migrations and the seeded demo through Compose. Pin dependencies and test a clean setup.
- [ ] Provision an AWS staging environment with a private database, HTTPS, a secret store, encrypted backups and a budget alert. Record teardown steps before provisioning.
- [ ] Gate releases on tests, accessibility, security and evaluations. Keep the marketing site and isolated synthetic demo public only after review. Restrict staging connectors to authorized test users.
- [ ] **Proof** — Deploy a versioned release, reject a deliberately failing build and roll back the previous good image. Confirm existing cases survive and the public demo cannot reach private data.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-23.md`. Review and commit the scoped changes.

#### 24 · Operate through failure

Find a slow or missing investigation and recover it without guessing.

Study stages 23 · 16 h estimate

**Planned files** — `ops/dashboards/`, `ops/runbook.md`, `tests/load/`, `reports/incident.md`

- [ ] Trace each request through ingestion, worker, retrieval, review and follow-up. Monitor queue lag, errors, stream freshness, human overrides and cost per correct case.
- [ ] Run a documented load profile and compare observed percentiles with the proposed budgets. Exercise an outage, a delayed provider event, a stopped worker and a disconnected browser.
- [ ] Restore a backup into an isolated environment, compare record counts and unresolved balances, and write an incident report with an owner for each action.
- [ ] **Proof** — Trace one incident from detection to recovery. Show that accepted work survives and no retry creates a second follow-up. Report the actual recovery time.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-24.md`. Review and commit the scoped changes.

#### 25 · Pilot with operators

Test whether the workflow improves work for a real person.

Study stages 24 · 12 h estimate

**Planned files** — `docs/pilot.md`, `reports/pilot.csv`, `docs/rollout.md`

- [ ] Return to the original operator or a labelled peer simulation. Run read-only shadow mode first. Compare manual review, rules and the assisted console on balanced unseen cases.
- [ ] Record handling minutes, missed corrections, unnecessary reviews, repeat work, adoption and override reasons. Include staffing and recurring costs only when a defensible baseline exists.
- [ ] Fix the largest observed friction point and retest it. Decide whether to launch, revise or stop. Define support ownership, rollout limits and rollback triggers.
- [ ] **Proof** — Produce a signed-off acceptance record or an explicitly simulated report. Keep observed outcomes separate from projections. Do not claim business savings from synthetic trials.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-25.md`. Review and commit the scoped changes.

#### 26 · Hand over and defend the product

Finish with a working demo, reproducible evidence and two interview stories.

Study stages 25, 26 · 12 h estimate

**Planned files** — `README.md`, `docs/handover.md`, `docs/architecture.md`, `portfolio/case-study.md`, `portfolio/demo.mp4`

- [ ] Have a peer start from a clean checkout using the documented setup. Include an API specification, data flow, architecture decisions, release notes, support guide and rollback procedure.
- [ ] Record a three-minute demo showing the late failure, one linked follow-up, a blocked action and outage recovery. Publish a safe case study only after checking data and licences.
- [ ] Rehearse the FDE interview with an operator objection and a changed connector contract. Rehearse the AI interview with a mistaken route, a bad citation and the cost comparison.
- [ ] **Proof** — A peer can reproduce the demo and explain the limitations. Final evidence includes tested URLs, a tagged commit, sanitized test results, measured metrics and a clear account of your contribution.
- [ ] Save the actual result, reproduction steps, limitation and revision in `reports/stage-26.md`. Review and commit the scoped changes.
