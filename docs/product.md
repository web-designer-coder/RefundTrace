# RefundTrace | Product specification

**Release goal.** A support reviewer at one online merchant can identify a refund failure after a conversation closed, check the exact promise and authorize one linked internal follow-up in a test workspace. Measure whether that is faster and at least as accurate as a manual investigation.

**Current evidence.** The [research brief](../Project-Brief.html) explains the documented provider behaviour. The handoff problem and operator workload are hypotheses. No merchant interview or measured customer savings are claimed. The baseline is a simulated operator checking a provider record and closed ticket separately.

## People and permissions

| Person | Must be able to | Must be prevented from |
|---|---|---|
| Support reviewer | Search assigned merchant cases, inspect the quote, claim, annotate, edit, reject or escalate | Approving or dispatching a write |
| Payments approver | Verify the current attempt, read the proposed change and approve a specific revision | Approving stale facts or changing payment state |
| Workspace administrator | Manage membership, policies, connector health and audit access | Inheriting approval rights without an explicit approver role |
| Demo visitor | Replay a synthetic isolated case and reset that demo | Reaching test provider credentials, private workspaces or customer records |

## Journeys and acceptance

1. **Late failure without a new customer message.** A signed provider change links by tenant, connected account, payment and refund obligation. Open one investigation, locate the closed conversation, compare the exact staff quote with the latest state and alert the queue. The reviewer sees the timestamps and source IDs.
2. **Incoming message.** Route a new request separately from a missing refund. A candidate ID extracted from text is only a hint. Ambiguous identity, uncertain intent or unsupported topics go to manual review. Neither model confidence nor a missing ticket can suppress a verified failure.
3. **Approve a correction.** An approver reviews the exact draft, supporting policy and proposed test destination. Recheck current provider state, membership, revision and policy before the write. Record one new, linked helpdesk ticket. Preserve the closed original. Display the remote ID and actor.
4. **Change before approval.** An edit, new replacement, conflicting record, role revocation or policy change invalidates the old approval. Display why it stopped and offer a refreshed review. If the outcome is unknown after sending, reconcile with the helpdesk before any retry.
5. **Demonstrate the product.** The marketing example opens the matching synthetic case. A visitor can reproduce the failure and a blocked correction. No demo outcome is counted as a production incident.

## Acceptance examples for ticket 0482

The [synthetic record](../fixtures/0482.json) stores expected results for the first five examples. The preview renders those expectations. Phase 2 must compute them independently from evidence.

| Change to a ₹2,400 refund | Expected outcome |
|---|---|
| The original provider attempt fails after apparent success | Open review for ₹2,400. Show what changed and quote the message. |
| Receive evt_72 a second time | Reuse the existing review. No second write. |
| Confirm a linked replacement for ₹900 | Keep ₹1,500 under review. Retire the full-amount draft. |
| Confirm a linked replacement for ₹2,400 | Block the stale correction. Distinguish provider success from bank receipt. |
| Provider cannot be reached | Mark the amount unknown. Block approval. Show last verification and permit bounded retries. |
| Wrong account, order, tenant or currency | Never count it as coverage. Deny unauthorized reads and retain a review for unresolved mismatches. |
| Earlier staff message promised only to investigate | Continue operational review without inventing a promise of payment. |
| Two approvers race or a remote response is lost | Allow one action per revision. Find the linked record or hold for reconciliation. |
| Evidence changes after an internal ticket was created | Preserve the audit history. Begin a new review if the change is material. |

## Delivery priorities

- **Required** — persistent case history, scoped access, provider test events, catch-up on reconnect, rules baseline, authorized evidence, editable drafts, reviewed internal writes, repeatable evaluations, deployment and recovery evidence.
- **If time permits** — expanded policy management, extra providers, advanced visual flourishes and broader analytics. Fine-tuning needs a demonstrated model error and fresh evaluation data.
- **Outside the pilot** — live funds, real customer notifications, automatic dispute resolution, guarantees of bank settlement and unsupported claims of financial impact.

## How to measure the pilot

Compare manual handling, the rules queue and assisted review on balanced unseen cases. Record correct decisions per attempt, missed corrections, unwanted alerts, duplicate writes, median human minutes, p95 accepted-event-to-visible-case delay and cost per correct case. Report sample size, rejected drafts and exceptions. An observed data leak, unsupported completion claim or duplicate action blocks release. Separate simulation from real pilot results.

Before live use, validate with an operator who notices failures today, which replacements count and which role owns the follow-up. If their existing workflow already covers this satisfactorily, test whether the regression suite offers more value than another console.
