"""USD estimates for metered Responses API calls using pinned standard text rates."""

import re
from decimal import Decimal

# USD per million standard input, cached input and output tokens, respectively.
PRICE_SCHEDULE = "openai-standard-text-v1"
STANDARD_RATES = {
    "gpt-4.1-mini": ("0.40", "0.10", "1.60"),
    "gpt-5.4-mini": ("0.75", "0.075", "4.50"),
}


def estimate_usd(model, usage):
    """Unknown models, alternate pricing tiers and missing usage stay unpriced."""
    if not model or not usage or usage.get("service_tier") not in (None, "default"):
        return None
    rates = next(
        (
            value
            for key, value in STANDARD_RATES.items()
            if model == key
            or (
                model.startswith(key + "-")
                and re.fullmatch(r"\d{4}-\d{2}-\d{2}", model.removeprefix(key + "-"))
            )
        ),
        None,
    )
    if rates is None:
        return None
    incoming = usage.get("input_tokens")
    outgoing = usage.get("output_tokens")
    details = usage.get("input_tokens_details") or {}
    if details.get("cache_write_tokens"):
        return None
    cached = details.get("cached_tokens", 0)
    if any(type(value) is not int or value < 0 for value in (incoming, outgoing, cached)):
        return None
    if cached > incoming:
        return None
    return sum(
        count * Decimal(rate)
        for count, rate in zip((incoming - cached, cached, outgoing), rates, strict=True)
    ) / Decimal(1_000_000)
