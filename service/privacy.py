"""Keep provider inputs free of user prose and diagnostics free of payloads."""

import re

EMAIL = re.compile(r"(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}")
CONTACT = re.compile(r"(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)")
SECRET = re.compile(r"(?i)(?:bearer\s+|(?:sk|whsec|rk)[_-](?:test_|live_)?)\s*[A-Za-z0-9_.-]{8,}")

REFUND_WORDS = frozenset(
    [
        "refund",
        "payment",
        "failed",
        "pending",
        "replacement",
        "partial",
        "settlement",
        "provider",
        "verified",
        "bank",
        "account",
        "merchant",
        "obligation",
        "dispute",
        "delay",
        "success",
        "status",
        "duplicate",
        "completed",
        "verify",
        "evidence",
        "credit",
        "approval",
        "receive",
        "amount",
        "records",
        "unavailable",
        "original",
        "unknown",
        "confirmation",
        "attempts",
    ]
)

APPROVED_REPLIES = (
    "We are checking the provider record.",
    "We are reviewing your refund request and will follow up after verification.",
    "We are checking a failed refund attempt and reviewing any subsequent activity.",
)


def redact(text):
    value = SECRET.sub("[secret]", text)
    value = EMAIL.sub("[email]", value)
    return CONTACT.sub("[number]", value)


def diagnostic_fields(request_id, method, route, status, elapsed, error_type):
    # Keep a narrow schema. Never include request URLs, arguments, headers, raw exceptions or text.
    return {
        "request_id": request_id,
        "method": method,
        "route": redact(route),
        "status": status,
        "duration_ms": elapsed,
        "error": redact(error_type) if error_type else None,
    }


def provider_query(text):
    """Retain only fixed domain words, removing all names, identifiers and free text."""
    return " ".join(
        dict.fromkeys(
            word for word in re.findall(r"[a-z]+", redact(text).casefold()) if word in REFUND_WORDS
        )
    )[:160]


def provider_draft(payload):
    """Rebuild a hosted draft request from safe constants and opaque source aliases."""
    from service.ai_assist import PASSAGES

    policy = {item["id"]: item["text"] for item in PASSAGES}
    sources = []
    aliases = {}
    for item in payload.get("sources", [])[:9]:
        identifier = item.get("id", "")
        if identifier in policy:
            kind, text = "policy", policy[identifier]
        elif item.get("type") == "provider_attempt" and identifier.startswith("attempt:"):
            kind = "attempt"
            # This value was created by the server, but only encode the recognized final state.
            state = item.get("state")
            if state not in ("pending", "unknown", "failed", "succeeded"):
                continue
            text = "Provider attempt state: " + state
        else:
            continue
        alias = f"{kind}:{len(sources) + 1}"
        aliases[alias] = identifier
        sources.append({"id": alias, "text": text})
    return {
        "options": [item for item in APPROVED_REPLIES if item in payload.get("options", [])],
        "sources": sources,
    }, aliases
