# Stage 2 — Policy PDF ingestion

Administrators open **Workspace controls → Policy library** to upload a searchable PDF, preview extracted text by page, publish a version, or retire it. Use a stable policy key for successive versions of a document. Effective dates use UTC. Uploading the same bytes with the same tenant, key and effective date returns the existing version. The same file can belong to a separate tenant or start a new effective period.

## Lifecycle and provenance

1. An administrator uploads a PDF with a policy key, title and effective date. The original bytes and checksum are stored in PostgreSQL.
2. A separate worker claims the job with a lease. Extraction runs outside the database transaction in a child process with a 20-second deadline. The Linux release also applies a 256 MiB address-space limit to the extractor.
3. The library shows queued, extracting, ready, needs review or failed. Retryable failures receive up to three attempts with backoff. An administrator can reprocess a draft. A published or retired version keeps its extracted content.
4. The worker records text and readable status for every page. Chunks retain their page, position and detected heading. The browser renders extracted text as plain text.
5. Publishing requires successful extraction on every page. The newest effective version of each key enters the current corpus. A future version becomes current on its effective date. Retiring a current version stops it from being returned and does not silently reactivate the prior one. Canceling a scheduled version leaves the current version in force.

Limits are 4 MiB, 80 pages and 16,000 extracted characters per page. PDFs need a selectable text layer. OCR, password-protected PDFs and rich-layout reproduction are outside this ingestion workflow. Upload, extraction, reprocessing, publish and retire events appear in administration history.

The current corpus is exposed internally through `current_policy_chunks`. The view respects tenant row-level security on its source tables, and it emits only the effective published version for each policy key. PostgreSQL invoker semantics are documented in [CREATE VIEW](https://www.postgresql.org/docs/17/sql-createview.html). The [Stage 3 runbook](stage-3-policy-search.md) covers how investigations retrieve and cite this corpus.

## API

All routes are under `/v1/admin/policy-documents` and require an administrator session. Writes require the existing CSRF token.

| Method | Route | Purpose |
|---|---|---|
| GET | Collection | Paginated versions and extraction state |
| POST | Collection | Raw `application/pdf` body with `document_key`, `title` and `effective_from` query parameters |
| GET | `/{id}?page=1` | Metadata and one page of the extracted-text preview |
| POST | `/{id}/publish` | Publish a ready draft |
| POST | `/{id}/retire` | Retire a published version |
| POST | `/{id}/reprocess` | Queue another extraction attempt on a draft |

Run the policy lifecycle tests against the local development PostgreSQL instance. They use a temporary database and verify separate tenant publications, duplicate upload, current-version selection, retirement, unreadable pages and retry exhaustion.

```powershell
rtk proxy uv run --frozen pytest -q tests/test_policy_documents.py
```

## Local acceptance

- All 52 Python tests passed, including lease recovery and rejection of a stale worker result. PostgreSQL and PGlite schema checks, TypeScript and Ruff also passed.
- The isolated Docker deployment exercised the non-root Linux extractor. Chrome uploaded PDFs, previewed the second page, published and retired a policy, and blocked publishing a document with an unreadable page. The policy library fit at 390 pixels and passed the selected automated axe checks.
