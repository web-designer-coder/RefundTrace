# Phase 3 · Events and integrations

Phase 3 adds a signed synthetic payment webhook, a tenant-scoped server-sent event stream, and a clearly labelled local helpdesk simulator. All connector traffic stays on the local machine.

## Payment events

`POST /v1/webhooks/stripe-test` accepts a synthetic `refund_snapshot.updated` envelope. Requests use Stripe’s timestamp and HMAC-SHA256 signature format with a five-minute replay window. The app validates the entire snapshot, locates the obligation within the configured `shop` tenant, and enqueues it in the existing durable inbox. Connector plus event ID deduplicates retries. Reusing an ID with changed content returns a conflict. The worker reconciles accepted events and updates audit history.

The local endpoint signing key is generated at `data/local/stripe_test.secret`, ignored by Git. This adapter uses the Stripe signature format but its synthetic snapshot event is a local simulator contract. It is not registered with Stripe and does not call Stripe’s network API.

## Live case stream

Authenticated `GET /v1/stream?after=<audit-id>` emits `case_update` server-sent events with case IDs, current revisions, and resumable audit cursors. The stream runs under the authenticated tenant’s database scope and sends periodic keepalives.

## Helpdesk simulator

Approvers can queue an approval through the Phase 2 approval flow. An administrator can call `POST /v1/simulator/helpdesk/dispatch` to complete one queued item. The simulator marks its outbox row sent, returns a synthetic remote ID, updates the case to `linked`, and records an audit event. Repeated dispatch with an empty queue does not duplicate delivery. It sends no real customer message.

## Verify

The implementation includes both the simulator and configurable Stripe and Zendesk adapters. The broader suite covers signed event mapping, deduplication, tenant-scoped streams, retry reconciliation, and one-time simulator delivery. Real sandbox calls need provider credentials and remain unverified.
