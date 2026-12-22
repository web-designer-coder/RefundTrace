# Local journey verification

The rebuilt release was checked with Chrome and a disposable PostgreSQL-backed
Compose stack. The workspace uses synthetic cases and a helpdesk simulator.

## Results

- Landing navigation, blueprint hover, evidence scenarios and field notes worked.
- Sign-in, sign-out, invitation registration, password confirmation and session
  restoration worked. Administrators can suspend and reactivate members.
- A reviewer claimed a case, recorded a note, ran an investigation, viewed a
  policy citation, recorded feedback and saved a draft.
- A separate approver queued approval. An administrator dispatched the simulated
  follow-up. The linked state persisted after reload.
- PDF upload, preview, reprocessing, publication and retirement worked.
- Queue search and filters, locked case controls, and fractional rupee display
  were checked in Chrome.
- 81 Python tests, two database schema checks, TypeScript, lint and formatting
  passed. The browser checks included mobile widths and automated accessibility
  checks. The release smoke test passed with ten concurrent live subscriptions.

## Changes from the first pass

The workspace now supports one-time reviewer invitations, isolates local demo
session cookies by port, preserves fractional amounts and clears case details
when queue filters change. Local test configuration now explicitly selects
fallback inference unless a test opts in.

## Scope

The browser workflow used local inference and synthetic records. Hosted model
requests, live Stripe and Zendesk delivery, cloud deployment and exhaustive
manual accessibility testing were not verified in this run.

The registration browser regression is available through
`python -m scripts.browser_registration` with the isolated QA Compose environment
used by the release workflow. Run it only against a disposable QA stack.

