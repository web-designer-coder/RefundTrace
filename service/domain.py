"""Pure reconciliation. Amounts are always integer minor units."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Outcome:
    state: str
    remaining: int | None
    reason: str


def reconcile(amount: int, currency: str, attempts: list[dict], verified: bool = True) -> Outcome:
    if amount <= 0:
        raise ValueError("Obligation must be positive")
    if not verified or not attempts:
        return Outcome(
            "hold", None, "Current provider status is unavailable. Verify it before approval."
        )
    seen = {}
    for a in attempts:
        key = (a["connector"], a["provider_ref"])
        facts = (a["amount_minor"], a["state"])
        if (
            a.get("currency", currency) != currency
            or a["amount_minor"] <= 0
            or (key in seen and seen[key] != facts)
        ):
            return Outcome("hold", None, "Conflicting payment evidence requires verification.")
        seen[key] = facts
    if any(state not in ("failed", "succeeded") for _, state in seen.values()):
        return Outcome("hold", None, "At least one payment attempt is still unverified.")
    covered = sum(value for value, state in seen.values() if state == "succeeded")
    if covered > amount:
        return Outcome(
            "hold", None, "Reported coverage exceeds the obligation. Check for a duplicate."
        )
    if covered == amount:
        return Outcome(
            "superseded",
            0,
            "Verified attempts cover the full amount. Block the earlier correction.",
        )
    if covered:
        return Outcome(
            "review",
            amount - covered,
            "A replacement covers only part of the amount. Review the remaining balance.",
        )
    return Outcome(
        "review",
        amount,
        "The payment failed. Check the support reply before preparing a correction.",
    )
