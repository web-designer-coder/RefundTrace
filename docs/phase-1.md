# Phase 1 verification record

This is the original Phase 1 snapshot. Later implementation changed the running API from fixture mode to the PostgreSQL-backed local workspace. See the [current Phases 1–4 audit](phase-1-4-acceptance.md) for up-to-date status.

**Decision** — Ready for backend implementation. The preview is a fixed example, separate from the production workflow.

## Delivered

- [Scope, roles, user journeys and acceptance examples](product.md)
- [Architecture, entity relationships, API decisions and failure boundaries](architecture.md)
- [Visual standards and interaction rules](design.md)
- [Seven-phase delivery tracker and local setup](../README.md)
- [Executable schema](../db/schema.sql) and [constraint checks](../web/tests/schema.test.mjs)
- [Preview contract tests](../tests/test_preview.py) and [case 0482](../fixtures/0482.json)

## Verification on this workstation

| Check | Result |
|---|---|
| Python 3.13, uv environment and locks | Environment synced. Eight pytest checks passed. Ruff lint and formatting passed. |
| Node 24 and npm | Dependencies installed and locked. Next.js production build and TypeScript check passed. |
| PostgreSQL schema | The same constraint suite passed on PGlite, a disposable PostgreSQL 16.15 container and the PostgreSQL 17.12 Compose service. It checks tenant-scoped references, order consistency, replay keys, positive amounts, target binding, approval uniqueness and one outbox record per approval. |
| Docker | The development database passed its health check and accepted a TCP connection at 127.0.0.1 on port 15432. Windows reserved the original port 55432. The PostgreSQL 17 image came from the Docker Official Images mirror on ECR Public. The test left zero temporary schemas and zero public tables. |
| Browser | Exercised all five scenario controls at 320, 390, 820 and 1440 CSS pixels in local Chrome. Verified amounts and no page overflow. Rechecked the review label at 1280 pixels. |
| Web and API | Local web page returned HTTP 200. API health identified fixture mode. No external connector credentials were used. |

To reproduce the UI check, open the local preview, switch from late failure through duplicate, partial replacement, full replacement and provider offline. Expect ₹2,400, ₹2,400, ₹1,500, ₹0 and an unknown amount respectively. These are expected outputs from the fixture. The Phase 2 implementation must independently derive the results.

No real operator pilot, cloud deployment, model inference, event stream or live provider write was performed.
