# Tracedot / RefundTrace · Follow-up acceptance review

This review supersedes the [original 48-item audit](phase-1-6-audit.md). Scope is the local INR pilot with synthetic tickets, a human approval boundary and an internal helpdesk simulator. No real-world transfers or outbound helpdesk writes were attempted.

## Reassessment by phase

| Phase | Implemented and checked | Still unproven |
|---|---|---|
| 1 · Strategy and architecture | Product scope, user journeys, design standards, repository setup and architecture reflecting the actual worker thread and in-memory retrieval | No remote repository or published release was used |
| 2 · Backend | FastAPI, four migrations, PostgreSQL, auth, tenant boundaries, workflow, audit, processing, case APIs, admin role changes, suspension, policy publication and connector status | Admin APIs operate on provisioned accounts. Account creation is still a provisioning step. |
| 3 · Integrations | Signed synthetic and Stripe SDK events, tenant-bound secret routing, paginated recovery window, duplicate prevention, approval, simulation, failure handling and SSE with polling fallback | Real Stripe test-account delivery and provider outages. Zendesk was simulated as allowed. |
| 4 · AI | Intent training, policy retrieval, MiniLM embeddings, Qwen draft selection, evidence checks, read-only investigation branches and repeatable evaluations | Hosted OpenAI execution, real ticket quality, confidence calibration and operating costs at scale |
| 5 · Frontend | Identity, landing page effects, responsive blueprint, queue analytics, full-queue search, pagination, draft conflicts, administration and three-role workflow | Full assistive-technology and cross-browser review. Automated checks cover selected views. |
| 6 · Operations | Functional testing, access-control tests, dependency audits, AI evaluation, queue measurements, Docker deployment, recovery and rollback. Workflow and AWS files prepared. | GitHub-hosted run, AWS provisioning, SNS delivery, cloud restoration and sustained production load |

## Fixes and evidence

- Dispatch locks the case before claiming its queued action, checks for pending evidence, and revalidates the revision, draft digest, policy, recipient, verification and state. Regression tests cover a successful replacement arriving after approval and an administrator publishing new guidance. Both block stale delivery.
- Queue totals and filters run on the server. A test creates 26 cases, fetches page two and finds the oldest by search. Local edits survive stream refresh and require a conflict decision. Browser testing observed a second operator's update in 874 ms in one run.
- API access is tenant scoped. The Stripe test connector accepts distinct test key and signing-secret pairs via STRIPE_TEST_ROUTES, a JSON map keyed by tenant with key and secret properties. It binds routing to the verified signature. A single configured test account can use STRIPE_TENANT. Polling reconciles the previous 24 hours every five minutes when configured. Longer outages need a separate backfill. The isolated Compose release intentionally omits external credentials.
- A tenant administrator can change another member's role, revoke access, review connector backlog and publish guidance. Changes are recorded in admin history. Approval is still restricted to approvers.
- The assistant can defer, compare attempts or inspect a single attempt. It uses a deterministic finding and allows the model to choose only reviewed text. Citations to real attempts cannot authorize arbitrary model claims. The local LLM decodes one option label. It neither executes refunds nor generates unrestricted customer messages.
- The browser test checks keyboard and pointer explosion, logo navigation, sign-in, conflicting edits, approval, simulated dispatch and logout. The evidence cards fit at 320, 390, 540 and 760 CSS pixels. Axe ran WCAG 2 A, AA and 2.1 AA checks on the landing page, reviewer view and admin controls.

## Measurements and limits

| Check | Local result |
|---|---|
| Python suite | 49 passed |
| Schema | PostgreSQL and PGlite passed |
| Static checks | TypeScript, Ruff and CloudFormation lint passed |
| Dependencies | npm production audit and pip-audit reported no known vulnerabilities in the checked environments |
| Classification | Four-fold macro F1 of 0.7959 for hybrid routing, 0.6698 for logistic regression alone and 0.7196 for keyword rules |
| Policy search | Expected source ranked first for 12 of 12 synthetic queries with lexical and final hybrid retrieval |
| Local inference | Three CPU runs selected allowed options. Warm selections took approximately 2.7–2.9 seconds in the measured host run. No provider fee. |
| Load | 250 queue requests, concurrency four, median 177.7 ms, p95 748.3 ms after a database restart. Queue also served with ten simultaneous stream clients. |
| Recovery | Disposable restore matched case count, revision sum and audit count. During the outage authenticated data returned 503 and the public preview remained available. The database reconnected. |
| Rollback | Previous and new image pairs passed smoke checks against the migrated temporary database. An actual 15-second investigation timeout also triggered automatic rollback. The application now performs a full warmup before readiness. |

The classifier benchmark has 40 synthetic English examples. The retrieval blend was adjusted using the 12-query set. Both are development benchmarks. Obtain an independent labeled sample before making accuracy claims. No cloud deployment or external notification was authorized.

## Final rollout

After adding model warmup, the main local rollout passed the original 15-second investigation timeout. The API recorded 1.86 seconds for that investigation. The final 40-request smoke sample measured 47.0 ms median and 72.2 ms p95 with four concurrent requests. The transient QA stack was removed after recovery testing. The local release remains on port 3310 with local inference enabled.

## Reproduction

Follow the [local runbook](phase-6.md). Run the Python suite and the two schema checks. Run scripts.evaluate_ai for the offline classifier and lexical benchmark, scripts.evaluate_local for real ONNX inference, and scripts.browser_check for the UI. The browser write scenario and outage drill belong only on an isolated disposable stack.
