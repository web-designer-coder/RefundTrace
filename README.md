# RefundTrace

Tracedot is the interface for RefundTrace, a refund reconciliation and policy-grounded review workspace. It connects support conversations with payment attempts, calculates unresolved balances and helps reviewers prepare evidence-backed follow-ups.

The local demo uses synthetic records and a helpdesk simulator. It does not move money.

## What you can explore

- Animated landing page with interactive refund scenarios
- Live case queue, search, filters, payment evidence and audit history
- AI-assisted investigations with policy citations and draft suggestions
- Reviewer, approver and administrator workflows
- PDF policy upload, preview, publication and retirement
- Connector event inspection and replay in the local demo
- Model usage, investigation traces and evaluation reports

## Technology

| Area | Stack |
|---|---|
| Frontend | Next.js, React, TypeScript, CSS |
| Backend | Python, FastAPI, Pydantic, Uvicorn |
| Data | PostgreSQL, pgvector, SQL migrations |
| AI | Qwen2.5, MiniLM, ONNX Runtime, BM25, hybrid retrieval, OpenAI adapter |
| Processing | Background workers, Server-Sent Events |
| Integrations | Stripe and Zendesk adapters, local simulators |
| Delivery | Docker Compose, GitHub Actions, AWS CloudFormation |
| Tests | pytest, Playwright, TypeScript, Ruff |

## Run locally with Docker

Install Docker Desktop with Linux containers, Python 3.13 and uv. Start Docker Desktop and confirm that `docker info` reports a Server section. The following commands use PowerShell.

### 1. Clone the repository

```powershell
git clone https://github.com/web-designer-coder/RefundTrace.git
cd RefundTrace
```

### 2. Create the local release environment

Run this once on a fresh checkout. The file stays on your machine and must remain private.

```powershell
python -c "import secrets;open('.release.env','x',encoding='ascii').write('RELEASE_DB_PASSWORD='+secrets.token_hex(32)+'\n')"
uv sync --locked
```

### 3. Build and start

```powershell
docker compose --env-file .release.env -f compose.release.yaml build api web
docker compose --env-file .release.env -f compose.release.yaml up -d --wait
```

Open [Tracedot](http://127.0.0.1:3310/) or the [workspace](http://127.0.0.1:3310/workspace). Use the exact address shown.

### 4. Sign in

The migration job creates local demo accounts. Retrieve them privately in your terminal.

```powershell
docker compose --env-file .release.env -f compose.release.yaml run --rm --no-deps -T migrate cat /app/accounts/accounts.txt
```

| Username | Role |
|---|---|
| admin | Shop administrator |
| reviewer | Shop reviewer |
| approver | Shop approver |
| peer | Partner reviewer |
| partner_admin | Partner administrator |

### 5. Walk through a case

1. Explore the landing page and hover over the payment blueprint.
2. Sign in as reviewer and select case 0482.
3. Run an investigation and open its policy citation.
4. Load the suggested draft, edit it if needed and save.
5. Sign in as approver and queue approval for the same case.
6. Sign in as admin and dispatch the approved follow-up through the simulator.
7. Review the case history and workspace metrics.

Administrators can also invite new reviewers from Manage workspace. Invited users choose Sign up and enter their one-time code.

### 6. Enable local AI (optional)

The default release can run with lexical retrieval. To enable local model inference, download the pinned models and add `LOCAL_AI=1` to your private `.release.env`, then recreate the services. Model downloads require additional disk space and startup time.

```powershell
uv run --frozen python -m scripts.fetch_models
docker compose --env-file .release.env -f compose.release.yaml up -d --wait
```

### 7. Check or stop the release

```powershell
uv run --frozen python -m scripts.release_check
docker compose --env-file .release.env -f compose.release.yaml ps
docker compose --env-file .release.env -f compose.release.yaml stop
```

Keep the release environment and Docker volumes to retain your local data and accounts.

## Development and tests

For the standalone development setup, follow [the release guide](docs/phase-6.md) and [project documentation](docs/architecture.md). The Python integration tests require the development PostgreSQL service and its local environment.

```powershell
uv sync --locked
npm --prefix web ci
npm --prefix web run typecheck
npm --prefix web run test:schema
uv run --frozen ruff check service scripts tests
uv run --frozen ruff format --check service scripts tests
```

The [QA walkthrough](docs/qa-journey-results.md) records browser results. The release workflow runs additional integration and evaluation checks on an isolated stack.

## Documentation

- [Product and acceptance cases](docs/product.md)
- [Architecture](docs/architecture.md)
- [Visual design](docs/design.md)
- [Two-tenant walkthrough](docs/onboarding-walkthrough.md)
- [Investigation workflow](docs/stage-4-investigation.md)
- [Evaluation and deployment](docs/stage-6-final-evaluation.md)
- [Retrieval and hosted model evaluation](docs/retrieval-and-hosted-upgrades.md)

## Deployment scope

This is a local portfolio demonstration. Live provider calls require separately configured accounts and credentials. Hosted model quality, live provider delivery and cloud deployment require their own verification. AWS templates are provided under `infra/`.

Never commit environment files, generated passwords, database dumps or downloaded model weights.

