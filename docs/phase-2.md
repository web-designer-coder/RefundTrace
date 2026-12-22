# Phase 2 · Persistent backend

The local backend now persists synthetic refund investigations in PostgreSQL 17 and computes the refund position from payment attempts. A public, read-only preview remains available independently from the authenticated API.

## Shipped

- Versioned SQL migrations with checksum tracking, advisory locking, and an application database role with limited grants.
- Tenant-scoped records and PostgreSQL row-level security, including sessions, memberships, notes, event inbox, approval outbox, and append-only audit history.
- Local Argon2 password hashes, revocable eight-hour HTTP-only sessions, CSRF token checks, login throttling, and reviewer, approver, and administrator authorization.
- REST endpoints for queue and case reads, history, draft text, notes, assignment, escalation, reopening, rejection, administrator case creation, synthetic provider snapshots, and approval queueing.
- Deterministic reconciliation for successful, failed, partial, duplicate, replaced, pending, unverified, conflicting, and stale payment evidence.
- A durable PostgreSQL worker claims jobs with `SKIP LOCKED`, applies snapshots transactionally, retries failures, and ignores stale or duplicate events. Approval is revision and draft digest bound. Two concurrent approvals cannot both succeed.

## Local data and sign-ins

Setup seeds five fictional cases across two tenants. One tenant has reviewer, approver, and administrator users. A second tenant has a reviewer to exercise isolation. Generated sign-in credentials are in `data/local/accounts.txt`. This file is ignored by Git and must remain private.

The approval endpoint records a local queued action in the outbox. Phase 2 does not connect to a live processor or helpdesk and does not send money or messages. Phase 3 adds provider events and a labelled helpdesk simulator.

## Verify

From the RefundTrace directory, start the local database, apply migrations and seed cases with `rtk proxy uv run --frozen python -m service.setup`. Run `rtk proxy uv run --frozen pytest -q`. PostgreSQL integration tests create disposable databases and remove them after each test.

Phase 2 verification result: **25 tests passed**, including six PostgreSQL integration tests. The suite covers tenant isolation, role checks, migration idempotence, worker restart, event idempotence, optimistic revision checks, and concurrent approvals.
