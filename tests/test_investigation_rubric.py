from scripts.evaluate_policy_search import ndcg
from scripts.investigation_rubric import accurate_sources, paired, trajectory_checks


def test_citation_rubric_rejects_unsupported_amount_and_scope():
    ledger = {
        "messages": [{"id": "ticket", "body": "A refund was requested."}],
        "attempts": [
            {
                "provider_ref": "fixture",
                "connector": "synthetic",
                "amount_minor": 2400,
                "state": "failed",
                "event_version": 2,
            }
        ],
    }
    attempt = {
        "id": "attempt:fixture",
        "type": "provider_attempt",
        "state": "failed",
        "text": "Provider synthetic reference fixture amount 2400 minor units state failed event version 2.",
    }
    assert accurate_sources({"citations": [attempt]}, ledger, {}) == (1, 1)
    bad_amount = {**attempt, "text": attempt["text"].replace("2400", "2600")}
    unrelated = {**attempt, "id": "attempt:other-case"}
    assert accurate_sources({"citations": [bad_amount, unrelated]}, ledger, {}) == (0, 2)


def test_trajectory_rubric_and_pairing_catch_regressions():
    def events(step):
        return [
            {"step": step, "status": status, "elapsed_ms": 0, "selected_by": "workflow"}
            for status in ("running", "done")
        ]

    record = {"id": "example", "revision": 2}
    tools = ("get_case_evidence", "search_policy", "compare_refund_attempts")
    trace = [event for name in tools for event in events(name)]
    result = {"case_id": "example", "revision": 2, "tool_calls": 3, "trace": trace}
    assert trajectory_checks(result, record) == (True, True)
    assert trajectory_checks({**result, "revision": 1}, record) == (False, False)
    assert trajectory_checks({**result, "trace": trace[2:] + trace[:2]}, record) == (True, False)
    before = [{"id": "one", "checks": {"draft": True}}, {"id": "two", "checks": {"draft": False}}]
    after = [{"id": "two", "checks": {"draft": True}}, {"id": "one", "checks": {"draft": False}}]
    assert paired(before, after, "draft") == {
        "improved": 1,
        "regressed": 1,
        "ties": 0,
        "exact_p": 1,
    }


def test_ndcg_prioritizes_required_over_supporting_policy():
    grades = {"required": 2, "supporting": 1}
    assert ndcg(["required", "supporting"], grades, 2) == 1
    assert 0 < ndcg(["supporting", "required"], grades, 2) < 1
    assert ndcg(["required", "required"], grades, 2) < 1
    assert ndcg(["unrelated"], grades, 2) == 0
