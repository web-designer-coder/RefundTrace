"""Prepare or verify the synthetic two-tenant walkthrough through the loopback release API."""

import argparse
import json
import os
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import requests
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from scripts.release_check import ROOT, base, origin, run

POLICIES = (
    (
        "Shop Refund Review",
        (
            "SHOP REFUND REVIEW",
            "Refund evidence and provider ledger",
            "Match the original payment and each replacement to the shop ledger.",
            "Record the remaining refund amount before submitting a draft for approval.",
        ),
    ),
    (
        "Partner Refund Review",
        (
            "PARTNER REFUND REVIEW",
            "Refund evidence and provider ledger",
            "Use the partner settlement register and the partner order reference.",
            "Have a second reviewer confirm the remaining refund amount before a reply.",
        ),
    ),
)
ACCOUNT = "acct_11"
AMOUNT = 240000
EVENTS = "/admin/connector-events"
DISPATCH = "/simulator/helpdesk/dispatch"


def pdf_bytes(lines):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {
                    NameObject("/F1"): DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/Type1"),
                            NameObject("/BaseFont"): NameObject("/Helvetica"),
                        }
                    )
                }
            )
        }
    )
    commands = ["BT /F1 18 Tf 64 720 Td"]
    for index, line in enumerate(lines):
        if index:
            commands.append("0 -31 Td /F1 12 Tf")
        commands.append(f"({line}) Tj")
    content = DecodedStreamObject()
    content.set_data((" ".join(commands) + " ET").encode("ascii"))
    page[NameObject("/Contents")] = content
    stream = BytesIO()
    writer.write(stream)
    return stream.getvalue()


def api(client, method, path, **kwargs):
    response = client.request(method, base + path, timeout=14, **kwargs)
    if not response.ok:
        raise RuntimeError(f"{method} {path} returned {response.status_code}")
    return response.json()


@contextmanager
def session(role, credentials):
    with requests.Session() as client:
        client.headers["Origin"] = origin
        login = api(
            client, "POST", "/auth/login", json={"username": role, "password": credentials[role]}
        )
        client.headers["X-CSRF-Token"] = login["csrf"]
        try:
            yield client
        finally:
            client.post(base + "/auth/logout", timeout=10)


def until(read, accepted, description):
    deadline = monotonic() + 25
    while monotonic() < deadline:
        value = read()
        if accepted(value):
            return value
        sleep(0.35)
    raise RuntimeError("Timed out waiting for " + description)


def publish(client, title, lines):
    folder = ROOT / "data/local/onboarding-policies"
    folder.mkdir(parents=True, exist_ok=True)
    body = pdf_bytes(lines)
    (folder / (title.replace(" ", "-").lower() + ".pdf")).write_bytes(body)
    policy = api(
        client,
        "POST",
        "/admin/policy-documents",
        data=body,
        headers={"Content-Type": "application/pdf"},
        params={
            "title": title,
            "document_key": "handoff-refund-review",
            "effective_from": datetime.now(UTC).date().isoformat(),
        },
    )["document"]
    path = "/admin/policy-documents/" + policy["id"]
    policy = until(
        lambda: api(client, "GET", path)["document"],
        lambda doc: doc["ingestion"] == "ready" and doc["security_review"] == "clear",
        title,
    )
    if policy["publication"] == "draft":
        policy = api(client, "POST", path + "/publish")
    assert policy["is_current"]
    return policy["id"]


def check_policy_isolation(admin, partner, reviewer, peer):
    own = publish(admin, *POLICIES[0])
    other = publish(partner, *POLICIES[1])
    for administrator, reader, current, foreign, phrase in (
        (admin, reviewer, own, other, "shop ledger"),
        (partner, peer, other, own, "partner settlement register"),
    ):
        url = "/v1/admin/policy-documents/" + foreign
        assert administrator.get(origin + "/api" + url, timeout=10).status_code == 404
        citations = api(
            reader,
            "POST",
            "/cases/assist",
            json={"message": "Verify the refund amount in the provider ledger."},
        )["citations"]
        assert citations and {item["document_id"] for item in citations} == {current}
        mine = api(reader, "GET", f"/policy-sources/{current}/pages/1")
        assert phrase in mine["extracted_text"]
        assert (
            reader.get(base + f"/policy-sources/{foreign}/pages/1", timeout=10).status_code == 404
        )
    return {"shop_policy": own, "partner_policy": other}


def create_case(client, key):
    return api(
        client,
        "POST",
        "/cases",
        json={
            "order_id": key,
            "ticket_id": key,
            "obligation_id": key,
            "amount_minor": AMOUNT,
            "account_id": ACCOUNT,
            "currency": "INR",
            "message": "Support reported the refund as complete. Please check the provider ledger.",
            "sent_at": datetime.now(UTC).isoformat(),
        },
    )


def send(client, case, suffix, version, attempts):
    event_id = case["ticket_id"] + "-" + suffix
    # Reuse the case timestamp so the same synthetic submission is byte-for-byte stable.
    payload = {
        "event_id": event_id,
        "version": version,
        "account_id": case["account_id"],
        "obligation_id": case["obligation_id"],
        "currency": case["currency"],
        "verified": True,
        "occurred_at": case["messages"][0]["sent_at"],
        "attempts": attempts,
    }
    api(client, "POST", f"/cases/{case['id']}/events", json=payload)
    return event_id


def case_state(admin, case, state):
    return until(
        lambda: api(admin, "GET", "/cases/" + case["id"]),
        lambda value: value["state"] == state and not value["pending"],
        state,
    )


def approve(reviewer, approver, case):
    path = "/cases/" + case["id"]
    draft = api(
        reviewer,
        "PATCH",
        path + "/draft",
        json={
            "revision": case["revision"],
            "policy_version": case["policy_version"],
            "draft": "We are checking the provider record.",
        },
    )
    approval = {key: draft[key] for key in ("revision", "policy_version", "draft_digest")}
    approval["target"] = draft["ticket_id"]
    key = case["ticket_id"] + "-approval"
    assert (
        reviewer.post(
            base + path + "/approve", json=approval, headers={"Idempotency-Key": key}, timeout=10
        ).status_code
        == 403
    )
    route = path + "/approve"
    assert (
        api(approver, "POST", route, json=approval, headers={"Idempotency-Key": key})["status"]
        == "queued"
    )
    return route, approval, key


def attempt(reference, state):
    return {"provider_ref": reference, "state": state, "amount_minor": AMOUNT}


def late_replacement(admin, case):
    assert case["ticket_id"].startswith("rt-handoff-") and case["ticket_id"].endswith("-late")
    assert case["state"] in ("approved", "superseded")
    original = attempt(case["ticket_id"] + "-first", "failed")
    replacement = attempt(case["ticket_id"] + "-replacement", "succeeded")
    send(admin, case, "replacement", 2, [original, replacement])
    updated = case_state(admin, case, "superseded")
    assert updated["remaining_minor"] == 0 and updated["draft"] is None
    assert updated["actions"][-1]["status"] == "cancelled"
    assert api(admin, "POST", DISPATCH, params={"case_id": case["id"]})["status"] == "empty"
    return updated


def verify_replay(admin, partner, reviewer, case, event_id, params):
    path = EVENTS + "/" + event_id
    assert reviewer.get(base + path, params=params, timeout=10).status_code == 403
    assert partner.get(base + path, params=params, timeout=10).status_code == 404
    headers = {"Idempotency-Key": "walkthrough-replay"}
    assert api(admin, "POST", path + "/replay", params=params, headers=headers) == {
        "replay_number": 1,
        "duplicate": False,
    }
    result = until(
        lambda: api(admin, "GET", path, params=params),
        lambda item: item["result"] == "dead",
        "the replay outcome",
    )
    assert result["replay_count"] == 1
    assert api(admin, "POST", path + "/replay", params=params, headers=headers) == {
        "replay_number": 1,
        "duplicate": True,
    }
    updated = api(admin, "GET", "/cases/" + case["id"])
    assert updated["revision"] == case["revision"] and len(updated["events"]) == 1
    assert any(row["quarantined"] >= 1 for row in api(admin, "GET", EVENTS)["health"])
    return result["failure_code"]


def walkthrough(admin, partner, reviewer, approver, peer, verify):
    output = {
        "workspace": origin + "/workspace",
        **check_policy_isolation(admin, partner, reviewer, peer),
    }
    prefix = "rt-handoff-" + uuid4().hex[:8]
    keep, late, failure = [
        create_case(admin, prefix + "-" + label) for label in ("dispatch", "late", "failed")
    ]
    first = {}
    for case in (keep, late):
        first[case["id"]] = attempt(case["ticket_id"] + "-first", "failed")
        send(admin, case, "initial", 1, [first[case["id"]]])
    keep, late = [case_state(admin, case, "review") for case in (keep, late)]
    approval_path, old_approval, old_key = approve(reviewer, approver, late)
    failed_event = send(admin, failure, "invalid", 1, [first[keep["id"]]])
    failure = case_state(admin, failure, "hold")
    params = {"connector": "local:" + ACCOUNT}
    detail = api(admin, "GET", EVENTS + "/" + failed_event, params=params)
    assert detail["result"] == "dead" and detail["failure_code"] == "provider_reference_conflict"
    output.update(
        {
            "dispatch_case": keep["id"],
            "dispatch_ticket": keep["ticket_id"],
            "late_case": late["id"],
            "late_ticket": late["ticket_id"],
            "quarantined_event": failed_event,
            "quarantine_reason": detail["failure_code"],
        }
    )
    if verify:
        output["replay_result"] = verify_replay(
            admin, partner, reviewer, failure, failed_event, params
        )
        updated = late_replacement(admin, api(admin, "GET", "/cases/" + late["id"]))
        assert (
            api(
                approver,
                "POST",
                approval_path,
                json=old_approval,
                headers={"Idempotency-Key": old_key},
            )["status"]
            == "cancelled"
        )
        assert any(
            entry["action"] == "approval_invalidated_by_evidence" for entry in updated["history"]
        )
        output["late_state"] = updated["state"]
        approve(reviewer, approver, keep)
        assert (
            reviewer.post(base + DISPATCH, params={"case_id": keep["id"]}, timeout=10).status_code
            == 403
        )
        result = until(
            lambda: api(admin, "POST", DISPATCH, params={"case_id": keep["id"]}),
            lambda item: item["status"] == "sent",
            "the authorized simulated dispatch",
        )
        assert result["simulated"] and result["case_id"] == keep["id"]
        assert case_state(admin, keep, "linked")["actions"][-1]["status"] == "sent"
        assert api(admin, "POST", DISPATCH, params={"case_id": keep["id"]})["status"] == "empty"
        output["dispatch_state"] = "linked"
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--verify-all", action="store_true")
    actions.add_argument("--late-replacement", metavar="CASE_ID")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    project = os.getenv("COMPOSE_PROJECT_NAME", "")
    port = os.getenv("RELEASE_PORT")
    if not project.startswith(("tracedot-qa-", "tracedot-demo-")) or not port or port == "3310":
        parser.error(
            "Use an isolated tracedot-qa or tracedot-demo project and a separate loopback port"
        )
    if args.output and args.output.exists():
        parser.error("Use a new report path")
    credentials = dict(
        line.split()
        for line in run(
            "run", "--rm", "--no-deps", "-T", "migrate", "cat", "/app/accounts/accounts.txt"
        )
        .decode()
        .splitlines()
    )
    with ExitStack() as stack:
        admin = stack.enter_context(session("admin", credentials))
        if args.late_replacement:
            case = api(admin, "GET", "/cases/" + args.late_replacement)
            result = late_replacement(admin, case)
            output = {
                "case": result["id"],
                "state": result["state"],
                "remaining_minor": 0,
                "approval": "cancelled",
            }
        else:
            partner, reviewer, approver, peer = [
                stack.enter_context(session(role, credentials))
                for role in ("partner_admin", "reviewer", "approver", "peer")
            ]
            output = walkthrough(admin, partner, reviewer, approver, peer, args.verify_all)
    if args.output:
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(output, target, indent=2)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
