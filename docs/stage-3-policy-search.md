# Stage 3 — Published policy search and page citations

Publish a searchable PDF through **Workspace controls → Policy library**, then run an investigation in the review workspace. Each cited passage shows the applicable policy version and source page. **View policy page** fetches the full extracted page of that version under the caller's tenant identity.

## Retrieval and evidence boundaries

- PostgreSQL full-text search indexes chunk headings and text in a GIN index. The exact cosine search uses persisted 384-dimensional MiniLM vectors in pgvector. Hybrid retrieval fuses the lexical and vector ranks. [PostgreSQL text search indexes](https://www.postgresql.org/docs/17/textsearch-indexes.html) · [pgvector search](https://github.com/pgvector/pgvector#querying)
- Search and page lookups read only the currently effective published version for each policy key. Row-level security and explicit tenant predicates apply to both. New drafts, future versions, retired versions and other tenants' documents never enter results.
- Embeddings use the document title, detected heading and page chunk. The background worker indexes active chunks in leased batches; lexical search is available as soon as text is published. Exact vector or hybrid can be selected through `POLICY_SEARCH_MODE`; both can use lexical fallback while vectors are unavailable. Set `LOCAL_AI=1` and use the installed MiniLM tokenizer and weights for indexing.
- The default for an investigation is PostgreSQL lexical retrieval with a deterministic case-context rewrite only after the ticket text finds a lexical match. Cases with no applicable published passages abstain from drafting. The built-in demonstration policy remains available for workspaces that have never published a policy; retiring a tenant's policy does not turn the synthetic policy back on.
- Citations can expand from an individual chunk to its extracted parent page. A previous citation cannot reopen a page after its policy version stops being current. Publication, effective-version changes and retirement change the approval policy token so queued approvals under old policy evidence cannot dispatch.
- Uploaded policy text is handled locally. The optional hosted path is reserved for the original demo until the later privacy controls are in place.

## Development comparison

The 40 Stage 1 development cases were measured against the same six synthetic rules mirrored into a versioned page corpus. The 20 holdout cases were not scored. The following p95 values measure retrieval including query embedding when applicable, after model loading, rather than full investigation latency.

| Retrieval profile | Recall@2 | Recall@5 | Precision among results returned in top five | MRR@5 | p95 |
|---|---:|---:|---:|---:|---:|
| PostgreSQL lexical | 72.50% | 86.25% | 22.29% | .7125 | 9.70 ms |
| Exact MiniLM vector | 52.50% | 85.00% | 18.50% | .5000 | 67.70 ms |
| Hybrid fusion | 67.50% | 91.25% | 19.50% | .6496 | 71.71 ms |
| Lexical with unrestricted rewrite | 81.25% | 87.50% | 20.63% | .7417 | 4.75 ms |
| Lexical with guarded context rewrite | 81.25% | 87.50% | 20.63% | .7417 | 8.44 ms |
| Hybrid with heading-coverage reranker | 70.00% | 91.25% | 19.50% | .6821 | 72.78 ms |

Guarded lexical kept the Stage 1 lexical Recall@2 of 81.25%, had the strongest MRR in this comparison, and preserved explicit no-match behavior. Hybrid found more required passages somewhere in the top five but moved them down the list. Keep hybrid and exact vector as selectable profiles. HNSW, BM25 and graded nDCG are deferred pending a larger corpus and more detailed labels.

[Case-by-case measurements](stage-3-benchmark.json)

## Reproduce

The local DB image must provide pgvector for PostgreSQL 17. After backing up an existing PostgreSQL 17 database, keep the existing volume and start it with the pgvector image in Compose. Local source tests use the development database; the release uses its separate volume. If `.env` overrides the DB image, update it to the Compose default.

```powershell
rtk proxy docker compose up -d --wait db
rtk proxy uv run --frozen python -m service.setup
rtk proxy uv run --frozen pytest -q tests/test_policy_documents.py
rtk proxy uv run --frozen python -m scripts.evaluate_policy_search --output data/local/stage3-rerun.json
```

The measurement runner creates and removes a temporary database. It requires the existing local MiniLM weights and refuses to overwrite a prior result.

## Acceptance recheck

- The 53-test Python suite passed, including two-tenant retrieval, rejection of future and retired policy pages, and cancellation of a queued approval after retirement. PostgreSQL and PGlite schema checks, TypeScript and Ruff also passed.
- A repeat development run reproduced all retrieval quality scores. The isolated Docker worker persisted 384-dimensional MiniLM vectors in pgvector.
- Chrome uploaded and published a PDF, returned two citations on an investigation, opened the cited page, and denied reopening it after retirement. A fresh investigation then abstained because no current policy was available. The cited page text now wraps on mobile. The expanded citation fit a 390-pixel viewport and passed the selected automated axe checks.
- The existing Chrome smoke suite passed the landing-page checks, live draft-conflict handling and three-role simulated approval and dispatch. The main local release passed its rollout smoke checks with pgvector installed, including ten simultaneous subscriptions, and served the policy library and citation routes.
