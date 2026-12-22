import pytest

from service.domain import reconcile


def payment(ref, amount, state="succeeded", currency="INR"):
    return {
        "connector": "test",
        "provider_ref": ref,
        "amount_minor": amount,
        "currency": currency,
        "state": state,
    }


failed = payment("a", 240000, "failed")
partial = payment("b", 90000)


@pytest.mark.parametrize(
    "attempts,verified,state,remaining",
    [
        ([failed], True, "review", 240000),
        ([failed, failed], True, "review", 240000),
        ([partial, failed, partial], True, "review", 150000),
        ([failed, partial, payment("c", 150000)], True, "superseded", 0),
        ([failed, payment("b", 240000)], True, "superseded", 0),
        ([failed], False, "hold", None),
        ([failed, payment("b", 240000, currency="USD")], True, "hold", None),
        ([partial, payment("c", 160000)], True, "hold", None),
        ([failed, payment("a", 240000)], True, "hold", None),
        ([payment("a", 1, "pending")], True, "hold", None),
        ([], True, "hold", None),
    ],
)
def test_decision(attempts, verified, state, remaining):
    result = reconcile(240000, "INR", attempts, verified)
    assert (result.state, result.remaining) == (state, remaining)
