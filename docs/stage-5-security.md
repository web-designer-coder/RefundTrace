# Stage 5 — AI security and privacy

## Trust boundaries

- Support tickets and PDF text are untrusted. Control-language checks flag a limited set of patterns after Unicode normalization. A flagged ticket ends an investigation before any tool executes. A flagged PDF is excluded from publication and retrieval. Drafting requires recognizable refund context in the ticket. The local draft selector receives coarse evidence facts and preapproved reply options. Tenant document embeddings run locally.
- The policy worker parses PDFs in a bounded child process. The upload endpoint accepts up to 4 MiB and the parser accepts up to 80 pages. Forms, attachments, active content, unreadable pages and parse failures block publication. The workspace displays extracted text and flagged page numbers. It does not render original files.
- Administrators publish and retire versions. Checksums, uploader identity, effective dates, versions and publication history record provenance. After migration, the worker rescans previously ingested PDFs. Pending or restricted current versions stay out of retrieval without reviving a superseded version.
- Investigation tools reauthorize the current session, match the tenant and case revision and use a read-only transaction. Source IDs and PDF page references are validated. Hosted suggestions must use an approved reply and cite evidence from the current run. Reviewers save drafts against a policy version. Approval checks that version again and dispatch rechecks policy, evidence, draft and destination. Drafts saved before the migration require a fresh review and save.
- Request diagnostics contain route templates, generated request IDs, status, timing and error classes. Security audit events contain a category and timestamp. Stored tool traces expose bounded progress metadata through a tenant- and case-scoped endpoint. Authorized users still see the operational evidence needed to review a case.

## Quotas and hosted model behavior

| Operation | Per user per minute | Per tenant per minute | Environment variables |
| --- | ---: | ---: | --- |
| Policy uploads | 12 | 40 | `REFUNDTRACE_UPLOAD_USER_PER_MINUTE`, `REFUNDTRACE_UPLOAD_TENANT_PER_MINUTE` |
| Assist and investigations combined | 30 | 120 | `REFUNDTRACE_INVESTIGATE_USER_PER_MINUTE`, `REFUNDTRACE_INVESTIGATE_TENANT_PER_MINUTE` |

Both counters are checked in PostgreSQL. Rejected requests return HTTP 429 with `Retry-After`. An authorized upload consumes quota before validation and parsing.

The optional hosted demo model receives fixed reply choices, built-in policy rules, normalized attempt states and temporary source aliases. For hosted embeddings, the query is reduced to words from a fixed refund vocabulary. Uploaded policy text, ticket narratives, personal and operational identifiers, and credentials stay outside this model boundary. Set `OPENAI_API_KEY_FILE` to a mounted or locally readable secret, or inject `OPENAI_API_KEY` through the process environment.

The hosted adapter retries HTTP 429 once within the existing request budget when the provider delay is at most one second. Permanent quota errors and longer delays go directly to fallback. A failed draft request preserves evidence and abstains from a reply. Tests simulate upstream responses without incurring provider charges. [OpenAI rate limits](https://developers.openai.com/api/docs/guides/rate-limits)

## Defensive test matrix

Risk IDs follow the OWASP 2026 list. Coverage is scoped to the RefundTrace workflow. [OWASP Top 10 for LLM Applications](https://genai.owasp.org/top-10-for-llm-applications-2026/)

| Risk | Control and verification |
| --- | --- |
| LLM01 Prompt Injection | Flag ticket or PDF control language and keep raw prose outside draft selection. Tests verify zero tool calls for a flagged ticket and a blocked PDF publication. |
| LLM02 Sensitive Information Disclosure | Restrict provider payloads to fixed vocabulary and structured facts. Tests inspect synthetic outbound requests and diagnostic redaction. |
| LLM03 Excessive Agency | Scope tools to the caller and run them read-only. Tests verify that a policy change invalidates draft approval and dispatch. |
| LLM04 Supply Chain | Use locked dependencies, model integrity checks and an allowlisted release bundle. Verify the lock and inspect packaged contents. |
| LLM05 Data and Model Poisoning | Gate publication on a passive-file and extracted-content check. Tests exercise publication, provenance, replacement, rescanning and retirement. |
| LLM06 Unbounded Consumption | Enforce user and tenant quotas, PDF resource limits, agent limits and bounded provider retries. Tests exercise both quota layers and retry exhaustion. |
| LLM07 Misinformation | Derive monetary findings from the ledger and constrain reply wording. Tests exercise conflicting evidence, out-of-scope tickets and unsupported draft content. |
| LLM08 Hidden Context Exposure | Limit provider inputs and trace visibility. Tests confirm projected requests omit tenant narratives and trace responses omit stored draft and evidence text. |
| LLM09 Vector and Embedding Weaknesses | Filter vector, hybrid and lexical retrieval by tenant and active policy version. Tests cover retrieval, preview and citation isolation across tenants. |
| LLM10 Improper Output Handling | Validate provider proposals, tool arguments, citations and final decisions. Tests reject unauthorized citations, invalid policy page references and disallowed reply text. |

Run `uv run --frozen pytest -q` for the integration and regression suite, or `uv run --frozen pytest -q tests/test_ai_security.py tests/test_policy_documents.py tests/test_investigation_agent.py` for the AI boundaries. The keyword heuristic can flag benign documents mentioning prompts. Those documents require a revised upload, and scanned copies need searchable text before ingestion.
