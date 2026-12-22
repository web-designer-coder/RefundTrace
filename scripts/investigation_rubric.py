"""Score structured claims, source links and tool trajectories without a model judge."""

import re
from collections import Counter
from math import comb

from service.privacy import APPROVED_REPLIES

TOOLS = {"get_case_evidence", "compare_refund_attempts", "search_policy"}
STEPS = TOOLS | {"choose_next_tool", "select_review_draft"}
ATTEMPT_CLAIM = re.compile(r" amount (\d+) minor units state (\w+) event version (\d+)\.$")


def accurate_sources(answer, record, policy):
    messages = {f"message:{item['id']}": item["body"] for item in record["messages"]}
    attempts = {}
    counts = Counter(item["provider_ref"] for item in record["attempts"])
    for item in record["attempts"]:
        ref = item["provider_ref"]
        key = ref if counts[ref] == 1 else f"{item['connector']}:{ref}"
        attempts[f"attempt:{key}"] = (ref, item)

    def grounded(source):
        key, text = source["id"], source["text"]
        if key in policy:
            return text == policy[key]
        if key in messages:
            return text == messages[key] and source.get("type") == "support_message"
        if key not in attempts or source.get("type") != "provider_attempt":
            return False
        ref, attempt = attempts[key]
        claim = ATTEMPT_CLAIM.search(text)
        return bool(
            claim
            and text.startswith(f"Provider {attempt['connector']} reference {ref} amount ")
            and int(claim[1]) == attempt["amount_minor"]
            and claim[2] == source.get("state") == attempt["state"]
            and int(claim[3]) == attempt["event_version"]
        )

    sources = answer["citations"]
    matches = sum(grounded(source) for source in sources)
    return matches, len(sources)


def trajectory_checks(answer, record):
    """Check paired progress events, bounded retries and result scope independently of order."""
    opened = None
    completed = []
    calls = 0
    valid = True
    for entry in answer["trace"]:
        step, status = entry["step"], entry["status"]
        valid &= step in STEPS and entry["elapsed_ms"] >= 0
        if status == "running":
            valid &= opened is None
            opened = step
            calls += step in TOOLS
        else:
            valid &= step == opened and status in ("done", "stopped")
            opened = None
            if status == "done":
                completed.append(step)
    scoped = answer["case_id"] == record["id"] and answer["revision"] == record["revision"]
    required = TOOLS <= set(completed)
    completed_tools = [step for step in completed if step in TOOLS]
    order_ok = bool(completed_tools and completed_tools[0] == "get_case_evidence")
    searches = [entry for entry in answer["trace"] if entry["step"] == "search_policy"]
    bounded = (
        calls == answer["tool_calls"]
        and 3 <= calls <= 4
        and completed.count("get_case_evidence") == completed.count("compare_refund_attempts") == 1
        and (len(searches) == 2 or len(searches) == 4 and searches[-1]["selected_by"] == "fallback")
    )
    tool_accuracy = scoped and bounded and required
    draft_order = "select_review_draft" not in completed or completed[-1] == "select_review_draft"
    return tool_accuracy, bool(
        valid and opened is None and tool_accuracy and order_ok and draft_order
    )


def rubric(answer, record, gold, required, ranked, policy):
    matches, cited = accurate_sources(answer, record, policy)
    facts = answer.get("facts") or {}
    fact_claims = ("state", "remaining_minor", "amount_minor", "verified", "pending", "currency")
    reason = answer.get("abstention")
    draft = answer.get("draft")
    faithful = (
        all(key in facts and facts[key] == record[key] for key in fact_claims)
        and facts["state"] == gold["state"]
        and facts["remaining_minor"] == gold["remaining_minor"]
        and (
            (reason is None and answer["finding"] == record["reason"] and draft in APPROVED_REPLIES)
            or (reason is not None and answer["finding"] == reason["message"] and draft is None)
        )
        and (
            draft != APPROVED_REPLIES[2]
            or any(source.get("state") == "failed" for source in answer["citations"])
        )
    )
    relevant = answer["intent"] == gold["intent"] and bool(required.intersection(ranked[:2]))
    tool_accuracy, trajectory = trajectory_checks(answer, record)
    return (
        {
            "claim_faithfulness": faithful,
            "citation_accuracy": bool(cited and matches == cited),
            "answer_relevance": relevant,
            "tool_call_accuracy": tool_accuracy,
            "trajectory_valid": trajectory,
        },
        {"accurate_sources": matches, "sources": cited},
    )


def paired(before, after, key):
    old = {row["id"]: bool(row.get("checks", {}).get(key)) for row in before}
    new = {row["id"]: bool(row.get("checks", {}).get(key)) for row in after}
    if old.keys() != new.keys():
        raise ValueError("Paired comparison requires the same cases")
    wins = sum(new[case] and not old[case] for case in old)
    losses = sum(old[case] and not new[case] for case in old)
    discordant = wins + losses
    return {
        "improved": wins,
        "regressed": losses,
        "ties": len(old) - discordant,
        "exact_p": min(
            1.0, 2 * sum(comb(discordant, k) / 2**discordant for k in range(min(wins, losses) + 1))
        ),
    }
