> **Historical baseline.** See the [implementation and acceptance recheck](acceptance-recheck.md) for current status.

# RefundTrace / Tracedot · Local acceptance audit

**Decision — hold production release.** The synthetic demo runs locally. Keep external delivery disabled until dispatch revalidates incoming evidence. This audit changed no application code and created no cloud resources.

**Verified** means the named capability was demonstrated locally, or the requested design artifact was inspected. **Partial** identifies a specific gap. **Unverified** means an implementation exists but the relevant external execution was not demonstrated. The scope is a human-reviewed refund investigation and helpdesk workflow. It does not transfer money.

## Findings in priority order

1. **An approved follow-up can go out on outdated evidence.** In a disposable PostgreSQL fixture with the worker paused and Zendesk disabled, sign in as reviewer, save a failed-refund draft for case 0482, then approve as approver using the current revision, draft digest, policy and ticket. As admin, submit the [test event](../tests/test_postgres.py#L142) with version 3 and amount 240000, representing a successful replacement. Before processing it, call [dispatch](../service/api/integrations.py#L172). Approval returned 200, event acceptance returned 202, the case showed pending true, and dispatch returned sent. No external message was sent. The real connector shares this path. Under a consistent case lock, defer pending cases and recheck the approval against current evidence before claiming delivery. Regression tests should cover both arrival orders, concurrent workers and reapproval after a material change.
2. **The dashboard can undercount cases.** The [queue API](../service/api/cases.py#L123) defaults to 25 rows. The [workspace](../web/app/workspace/page.tsx#L66) fetches one page and computes search, counts and filters from those rows. Add server-side totals, search and pagination. Verify with a matching case on page two.
3. **Live updates can discard unsaved edits.** The [stream handler](../web/app/workspace/page.tsx#L104) reopens an active case and replaces local draft text with the saved value. Preserve dirty edits, show incoming changes and reconcile after reconnect. Test two reviewers with one unsaved draft.
4. **Mobile layout breaks.** Headless Chrome at 390 × 844 showed a hidden signed-in [logo](../web/app/workspace/workspace.css#L3). The blueprint canvas measured 324 px high and the third card ended about 345 px from its top, inside an overflow-hidden container. Scope the mobile selector to the caption and size the canvas to its content. Retest with text zoom and keyboard navigation.
5. **Provider and operating evidence is incomplete.** Exercise Stripe test mode end to end with an isolated tenant, verify hosted retrieval and draft quality on held-out tickets, then validate CI, alert delivery and rollback across distinct versions before claiming production readiness. AWS provisioning is outside the authorized local check.

## Acceptance matrix

### 1 · Strategy and architecture

| Item | Result | Evidence or remaining work |
|---|---|---|
| Product specifications and scope | Verified | [Roles, boundaries and acceptance goals](product.md) |
| User journeys and workflows | Verified | Review, escalation, approval and correction paths documented |
| Architecture and database | Partial | [Architecture](architecture.md) describes a separate worker and pgvector. Release uses an API thread and in-memory retrieval. Update the design to match. |
| Technology selection | Verified | FastAPI, PostgreSQL, Next.js and Python ML dependencies present |
| Repository and local setup | Verified | Local build environment and Docker stack run. Project and workflow appear untracked in the parent repository. Check in before CI. |
| Visual standards | Verified | [Design guidance](design.md), shared logo and theme |

### 2 · Backend

| Item | Result | Evidence or remaining work |
|---|---|---|
| FastAPI | Verified | Release proxy and authenticated requests passed |
| PostgreSQL and migrations | Verified | Release migration setup and both schema checks passed |
| Authentication and authorization | Verified | Session expiry, revocation, role and origin checks |
| Multi-tenancy | Partial | Database isolation passed. [Webhook routing](../service/api/integrations.py#L29) fixes the tenant to shop. |
| Complete REST APIs | Partial | Core case operations exist. Membership, policy administration and connector health management described in the product scope are incomplete. |
| Reconciliation | Verified | Tested synthetic INR obligations, failed attempts and replacements within supported scope |
| Background work and audit | Verified | Worker restart, edit conflicts and audit stream tests |
| Automated tests | Verified | 44 Python tests and two schema runs passed |

### 3 · Integrations and real time

| Item | Result | Evidence or remaining work |
|---|---|---|
| Stripe sandbox | Unverified | Signed fixtures and mocked provider lookup passed. No live test-mode round trip. |
| Zendesk or simulator | Verified | Allowed simulator completes approved work once. Real Zendesk was not contacted. |
| Signed webhooks | Verified | Integrity and replay tests passed |
| Real-time processing | Verified | Durable event processing and authenticated event stream exercised locally |
| Duplicate prevention | Verified | Replay keys, approval idempotency and repeat simulator dispatch tested |
| Failure recovery | Partial | Restart and mocked ambiguous delivery tested. Periodic provider catch-up remains unproven. |
| Human approval | Partial | Role and digest checks work. Pending evidence can bypass revalidation at dispatch. |
| Dashboard sync | Partial | Stream works. Dirty edits and fallback after disconnection need coverage and handling. |

### 4 · AI engineering

| Item | Result | Evidence or remaining work |
|---|---|---|
| ML pipeline | Verified | Reproducible TF-IDF and logistic regression training and evaluation |
| Ticket classification | Verified | Five classes. Measured quality trails the keyword baseline. |
| Transformer embeddings | Unverified | [Hosted embeddings adapter](../service/ai_provider.py) exists. Release uses local lexical retrieval. |
| LLM integration | Unverified | Mocked responses and fallback tested. No hosted generation run. |
| RAG and policy intelligence | Partial | Local retrieval passed synthetic queries. Grounded generation against live retrieval remains untested. |
| Investigation agent | Partial | Fixed read-only investigation sequence with evidence and draft assistance. No adaptive investigation demonstrated. |
| Evidence-backed recommendations | Partial | Source identifiers checked. Factual support for generated claims needs evaluation. |
| Automated evaluation | Verified | [Evaluation](../scripts/evaluate_ai.py) covers local intent and retrieval, excluding hosted generation |
| Performance and cost | Partial | Embedding cache and output limits exist. No measured hosted cost, latency or quality trade-off. |

### 5 · Frontend

| Item | Result | Evidence or remaining work |
|---|---|---|
| Identity and design system | Verified | Shared branded components, palette and typography |
| Cinematic site | Verified | Landing page loaded and logo reached revealed state in Chrome |
| Blueprint and exploded view | Verified | Reveal styles present. Hover entered exploded state and pointer exit restored it. |
| Interactive graphics | Verified | Custom SVG trace and layered cards respond to pointer movement |
| Enterprise dashboard | Partial | Reviewer login and workspace load passed. Queue completeness and edit safety need work. |
| Analytics and investigation | Partial | Investigation works. Metrics cover only the loaded page. |
| Frontend-backend integration | Partial | Sign-in, session, queue and investigation exercised. Full multi-role browser journey and pagination remain incomplete. |
| Responsive design and accessibility | Partial | Mobile defects reproduced. Keyboard, screen reader and contrast coverage incomplete. |
| Visual refinement | Partial | Fix hidden mobile branding and overlapping or clipped evidence cards |

### 6 · QA and deployment

| Item | Result | Evidence or remaining work |
|---|---|---|
| Functional and integration testing | Verified | Local tests, browser smoke checks and additional adverse scenario executed. The adverse scenario exposed a defect. |
| Security review | Partial | Role, session, cross-tenant, origin and safe-error checks passed. Provider routing and dispatch integrity need review before external use. |
| AI reliability | Partial | Malformed responses fail closed. Small synthetic benchmark lacks real-world grounding and calibration tests. |
| Performance optimization | Partial | Queue survived concurrent streams. Sustained load and event-to-screen latency remain unmeasured. |
| Docker and cloud | Partial | Docker release healthy. [AWS template](../infra/demo.yaml) linted locally only. |
| CI/CD | Partial | [Workflow](../../.github/workflows/refundtrace.yml) present. Remote run and deployment unverified. |
| Monitoring and error reporting | Partial | Structured errors, health checks and host alarm definition exist. Alert routing untested. |
| Deployment and recovery | Partial | [Prior local drills](phase-6.md) cover outage, restore and same-build rollback. Distinct-version rollback and cloud recovery unverified. |

## Recheck evidence

- Python suite 44/44. PGlite and PostgreSQL 17 schema runs passed. Ruff, TypeScript and CloudFormation lint passed.
- Local release check passed with ten simultaneous event subscriptions. Queue sample of 40 requests at concurrency four measured 178.4 ms median and 262.3 ms p95. This is a small local sample.
- Chrome at 1440 × 900 and 390 × 844 exercised the landing page, hover state, reviewer login, header visibility and sign-out. These were one-off checks.
- Four-fold classification macro F1 was 0.6698 versus 0.7196 for keywords on 40 synthetic English examples. The local retrieval benchmark ranked the expected policy first on 12/12 synthetic queries. Neither score measures hosted LLM accuracy.
