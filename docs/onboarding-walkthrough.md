# Two-tenant operations walkthrough

The [prepared demo workspace](http://127.0.0.1:3395/workspace) uses synthetic tickets, provider snapshots and helpdesk delivery. Open the [starter cases](../data/local/handoff-ready.json) to run the steps yourself or open the [completed examples](../data/local/handoff-completed.json) to show the outcome. The [automated walkthrough report](../data/local/handoff-verified.json) records the separate test run.

## Publish and verify both policies

1. Sign in as `admin` and open **Manage workspace → Policy library**. The shop tenant uses [Shop Refund Review](../data/local/onboarding-policies/shop-refund-review.pdf). It asks reviewers to use the shop ledger and confirm the outstanding amount before drafting.
2. Sign in as `partner_admin` in another browser profile. The partner tenant appears as `other`. Its [Partner Refund Review](../data/local/onboarding-policies/partner-refund-review.pdf) uses the partner settlement register and requires a second reviewer.
3. Select a policy and inspect page 1. The walkthrough uses the same policy key in both tenants. Once published, a reviewer can open only the policy source from their own tenant. The automated walkthrough asserts the cross-tenant preview and citation return HTTP 404.

## Inspect and replay a failed event

1. As `admin`, expand **Connector health and event replay**. Use **Failed and conflicting** and select the quarantined event in the starter report.
2. Check the snapshot version, processing times, failure reason and replay count. The fixture uses a provider reference already attached to a separate obligation.
3. Select **Replay original event**. The worker reprocesses the stored snapshot. The permanent conflict returns it to quarantine. Resubmitting the same replay request returns the existing replay number, and the case revision and ledger stay stable. A corrected snapshot needs a new event.

## Show a late replacement cancelling approval

1. Open the `late_ticket` from the starter report. The case starts with an approved follow-up waiting to dispatch.
2. Submit a synthetic full replacement with the command below. The event uses the original attempt plus a distinct succeeded attempt for the full amount.
3. Refresh the selected case. Its state is **Superseded**, the outstanding amount is zero, and the audit trail shows **approval invalidated by evidence**. The queued follow-up is cancelled.

```powershell
$env:COMPOSE_PROJECT_NAME = 'tracedot-demo-handoff'
$env:RELEASE_PORT = '3395'
$env:RELEASE_TAG = 'handoff'
$starter = Get-Content data/local/handoff-ready.json | ConvertFrom-Json
rtk proxy uv run --frozen python -m scripts.onboarding_demo --late-replacement $starter.late_case
```

## Walk through a successful dispatch

1. As `reviewer`, open `dispatch_ticket`. Run the investigation, inspect the policy citation and save the internal response draft after reviewing the evidence.
2. As `approver`, reopen the same ticket and select **Queue approval**. Approval binds the current revision, policy, exact draft and destination.
3. As `admin`, select that ticket and click **Dispatch approved follow-up**. The helpdesk simulator links the follow-up to that case. Verify **Linked** and the simulated dispatch in the audit trail.

The isolated release keeps its generated passwords in the Compose accounts volume. Retrieve the demo sign-ins from a private terminal in the RefundTrace folder. [Local release guide](phase-6.md)

```powershell
rtk proxy docker compose -p tracedot-demo-handoff --env-file .release.env -f compose.release.yaml run --rm --no-deps -T migrate cat /app/accounts/accounts.txt
```

## Repeat the automated walkthrough

Start an isolated `tracedot-qa-*` or `tracedot-demo-*` Compose project on a dedicated loopback port. Run `uv run --frozen python -m scripts.onboarding_demo --verify-all` from the project folder with that project's environment. For a new set of interactive starter cases, omit `--verify-all`. The runner uploads both PDFs through the policy API, exercises both display tenants, verifies event replay after quarantine and proves that the cancelled approval produces no dispatch.
