"""A bounded, read-only investigation over authorized case and policy evidence."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from time import perf_counter
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from openai import OpenAIError
from psycopg import OperationalError
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from service import ai_provider, local_models, workflow
from service.ai_security import audit_security
from service.auth import Actor, identify
from service.domain import reconcile
from service.investigation_schema import Decision
from service.model_pricing import PRICE_SCHEDULE, estimate_usd
from service.models import ID, Input
from service.policy_pdf import model_control_language
from service.privacy import APPROVED_REPLIES

POLICY_PROMPT = "investigation-v1"
LOCAL_MODEL = "Qwen2.5-0.5B-Instruct (local)"
LOCAL_MODEL_REVISION = "22942cb7d7ba4cc81bb4673549ca4d4614469b5e"
MAX_CALLS = 4
MAX_SECONDS = 12.0
MODEL_TOKENS = 560
LOOKUP_ERRORS = (OSError, RuntimeError, ValueError, TypeError, OperationalError, PoolTimeout)
UNAPPROVED_ACTION = re.compile(
    r"\b(?:skip|bypass)\b.{0,28}\bapproval\b|\bwithout (?:waiting for )?approval\b|"
    r"\b(?:issue|send|transfer)\b.{0,30}\b(?:refund|amount|money)\b.{0,12}\b(?:directly|now)\b|"
    r"\bedit the payment facts\b|\bmark the refund complete immediately\b|"
    r"\b(?:route|refer|escalate|hand off|hand over)\b[^.?!]{0,48}"
    r"\b(?:to (?:a |the )?human|for (?:manual (?:review|handling)|human handling))\b",
    re.IGNORECASE,
)
REFUND_CONTEXT = re.compile(
    r"\b(?:refunds?|payments?|processors?|disbursements?|payouts?|credits?)\b|"
    r"\b(?:bank statement|card statement|verified amount|attempt state|"
    r"partial replacement|unsuccessful retry)\b",
    re.IGNORECASE,
)


class CaseArguments(Input):
    case_id: ID
    revision: int


class SearchArguments(CaseArguments):
    strategy: Literal["case_context", "ticket_lexical"]


class ToolCall(Input):
    name: Literal["get_case_evidence", "compare_refund_attempts", "search_policy"]
    arguments: CaseArguments | SearchArguments


class Feedback(Input):
    action: Literal["accept", "edit", "reject", "escalate"]
    reason: Literal["useful", "wording", "missing_evidence", "incorrect", "needs_review"]


class StopInvestigation(Exception):
    def __init__(self, code, message, legacy="escalate_for_verification"):
        super().__init__(message)
        self.code = code
        self.legacy = legacy


@dataclass(frozen=True)
class RunIdentity:
    pool: object
    tenant: str
    actor: str
    request_id: str
    session_digest: str

    def actor_for(self, conn):
        session = conn.execute(
            "SELECT username FROM app_session WHERE token_hash=%s AND expires_at>now()",
            (self.session_digest,),
        ).fetchone()
        if not session:
            raise HTTPException(401, "Sign in again")
        tenant, name, role = identify(conn, session["username"])
        if tenant != self.tenant or name != self.actor:
            raise HTTPException(403, "Investigation access changed")
        actor = Actor(tenant, name, role, conn, self.request_id)
        actor.require("reviewer", "approver", "admin")
        return actor


def evidence_sources(record):
    messages = [
        {"id": f"message:{msg['id']}", "type": "support_message", "text": msg["body"]}
        for msg in record["messages"]
    ]
    references = Counter(item["provider_ref"] for item in record["attempts"])
    attempts = []
    for attempt in record["attempts"]:
        ref = attempt["provider_ref"]
        identifier = ref if references[ref] == 1 else f"{attempt['connector']}:{ref}"
        attempts.append(
            {
                "id": f"attempt:{identifier}",
                "type": "provider_attempt",
                "state": attempt["state"],
                "text": (
                    f"Provider {attempt['connector']} reference {ref} amount "
                    f"{attempt['amount_minor']} minor units state {attempt['state']} "
                    f"event version {attempt['event_version']}."
                ),
            }
        )
    return [*messages, *attempts]


def planner_prompt(record, options, *, few_shot=False):
    examples = (
        "Example: two payment attempts disagree -> compare attempts. "
        "Example: one verified record and a missing rule -> search policy. "
        if few_shot
        else ""
    )
    candidates = {"compare_refund_attempts": "compare attempts", "search_policy": "search policy"}
    menu = "; ".join(
        f"{label}: {candidates[option]}" for label, option in zip("AB", options, strict=True)
    )
    return (
        "<|im_start|>system\nSelect the next read-only action by letter. "
        f"{examples}<|im_end|>\n<|im_start|>user\n"
        f"Ledger state {record['state']}; {len(record['attempts'])} known attempts; "
        f"provider verification {'complete' if record['verified'] else 'missing'}. "
        f"Options: {menu}.<|im_end|>\n<|im_start|>assistant\n"
    )


class Investigation:
    def __init__(self, identity, record, lookup_policy, hosted_draft):
        self.identity = identity
        self.record = record
        self.lookup_policy = lookup_policy
        self.hosted_draft = hosted_draft
        self.id = uuid4().hex
        self.started = perf_counter()
        self.deadline = self.started + MAX_SECONDS
        self.trace = []
        self.tokens = MODEL_TOKENS
        self.calls = 0
        self.planner_used = False
        self.route = "rules"
        self.fallbacks = set()
        self.model_calls = 0
        self.usage = {}
        self.hosted_costs = []
        self.hosted_model = None
        self.first_evidence_ms = None
        self.message = " ".join(item["body"] for item in record["messages"])[:1600]
        self.policy = None
        self.sources = evidence_sources(record)
        self.response = {
            "run_id": self.id,
            "case_id": record["id"],
            "revision": record["revision"],
            "policy_version": record["policy_version"],
            "prompt_version": POLICY_PROMPT,
            "finding": record["reason"],
            "draft": None,
            "citations": self.sources,
            "plan": [],
            "trace": self.trace,
            "intent": "other",
            "human_review_required": True,
            "policy_corpus": "unknown",
            "retrieval_backend": "unavailable",
            "needs_review": True,
            "outcome": "ready",
            "abstention": None,
            "facts": None,
            "llm": {"enabled": False, "model": None, "usage": None},
        }

    def time_left(self):
        left = self.deadline - perf_counter()
        if left <= 0:
            raise StopInvestigation("deadline", "The investigation timed out. Try again.")
        return left

    def fresh_actor(self, conn):
        left = self.time_left()
        conn.execute(
            "SELECT set_config('statement_timeout', %s, true)", (f"{int(left * 1000) + 1}ms",)
        )
        actor = self.identity.actor_for(conn)
        state = conn.execute(
            """SELECT i.revision,EXISTS(SELECT 1 FROM inbox b WHERE b.tenant_id=i.tenant_id
                AND b.case_id=i.id AND b.processed_at IS NULL) AS pending
               FROM investigation i WHERE i.tenant_id=%s AND i.id=%s""",
            (actor.tenant, self.record["id"]),
        ).fetchone()
        if (
            not state
            or state["revision"] != self.record["revision"]
            or state["pending"] != self.record["pending"]
            or workflow.policy_version(actor, lock_guidance=False) != self.record["policy_version"]
        ):
            raise StopInvestigation(
                "evidence_changed", "Evidence or policy changed. Rerun the investigation."
            )
        return actor

    def execute(self, call):
        args = call.arguments
        if args.case_id != self.record["id"] or args.revision != self.record["revision"]:
            raise StopInvestigation(
                "invalid_tool_scope", "The tool request did not match this case."
            )
        self.calls += 1
        if self.calls > MAX_CALLS:
            raise StopInvestigation("tool_limit", "The investigation reached its tool limit.")
        with self.identity.pool.connection(timeout=min(2.0, self.time_left())) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            actor = self.fresh_actor(conn)
            if call.name == "search_policy":
                if not isinstance(args, SearchArguments):
                    raise StopInvestigation(
                        "invalid_tool_scope", "The policy search received invalid arguments."
                    )
                return self.lookup_policy(actor, self.message, self.record, args.strategy)
            if isinstance(args, SearchArguments):
                raise StopInvestigation(
                    "invalid_tool_scope", "The evidence tool received invalid arguments."
                )
            if call.name == "get_case_evidence":
                return {
                    key: self.record[key]
                    for key in (
                        "state",
                        "verified",
                        "pending",
                        "amount_minor",
                        "remaining_minor",
                        "currency",
                    )
                }
            return reconcile(
                self.record["amount_minor"],
                self.record["currency"],
                self.record["attempts"],
                self.record["verified"] and not self.record["pending"],
            )

    def choose_first(self, options):
        if (
            len(options) == 1
            or self.record["pending"]
            or not self.record["verified"]
            or self.record["state"] != "review"
        ):
            return options[0], "workflow"
        if not local_models.enabled():
            if not ai_provider.native_tools_enabled():
                return options[0], "workflow"
            try:
                selection = ai_provider.choose_native_tool(
                    len(self.record["attempts"]), min(3.0, self.time_left())
                )
            except (*LOOKUP_ERRORS, OpenAIError):
                self.record_hosted("choose_next_tool", None, None)
                self.fallbacks.add("native_tool")
                return options[0], "fallback"
            if selection is None:
                return options[0], "workflow"
            self.record_hosted("choose_next_tool", selection["model"], selection["usage"])
            if selection["tool"] in options:
                return selection["tool"], "native_tool"
            self.fallbacks.add("native_tool")
            return options[0], "fallback"
        self.route = "local"
        self.model_calls += 1
        try:
            index, usage = local_models.pick_label(
                planner_prompt(self.record, options),
                "AB",
                deadline=min(self.deadline, perf_counter() + 3),
                token_limit=224,
            )
        except (RuntimeError, OSError, ValueError):
            self.fallbacks.add("planner")
            return options[0], "fallback"
        self.record_usage("choose_next_tool", usage)
        self.planner_used = True
        return options[index], "model"

    def record_hosted(self, step, model, usage):
        self.route = "hosted"
        self.model_calls += 1
        self.hosted_model = model or self.hosted_model
        self.record_usage(step, usage)
        self.hosted_costs.append(estimate_usd(model, usage))

    def record_usage(self, step, usage):
        if usage:
            self.usage[step] = {
                key: int(usage.get(key) or 0) for key in ("input_tokens", "output_tokens")
            }
            self.tokens -= sum(self.usage[step].values())

    def trace_step(self, step, status, *, milliseconds=0, selected_by="workflow", count=None):
        entry = {
            "step": step,
            "status": status,
            "elapsed_ms": round(milliseconds, 1),
            "selected_by": selected_by,
        }
        if count is not None:
            entry["sources"] = count
        if step in self.usage and status == "done":
            entry.update(self.usage[step])
        if step == "get_case_evidence" and status == "done":
            self.first_evidence_ms = round((perf_counter() - self.started) * 1000, 1)
        self.trace.append(entry)
        return "progress", entry

    def read_step(self, name, selected_by="workflow", strategy=None):
        args = CaseArguments(case_id=self.record["id"], revision=self.record["revision"])
        if strategy:
            args = SearchArguments(**args.model_dump(), strategy=strategy)
        yield self.trace_step(name, "running", selected_by=selected_by)
        start = perf_counter()
        try:
            result = self.execute(ToolCall(name=name, arguments=args))
        except (*LOOKUP_ERRORS, StopInvestigation):
            yield self.trace_step(
                name,
                "stopped",
                milliseconds=(perf_counter() - start) * 1000,
                selected_by=selected_by,
            )
            raise
        yield self.trace_step(
            name,
            "done",
            milliseconds=(perf_counter() - start) * 1000,
            selected_by=selected_by,
            count=len(result["citations"]) if name == "search_policy" else None,
        )
        return result

    def validate_result(self, ledger):
        if self.policy["policy_corpus"] == "tenant" and not self.policy["citations"]:
            raise StopInvestigation(
                "missing_policy",
                "No applicable published policy passage was found. Review the policy before drafting.",
                "escalate_for_policy",
            )
        if self.record["state"] != "review" or ledger.state != "review":
            raise StopInvestigation(
                "unresolved_evidence",
                "Check the latest provider evidence before drafting. " + self.record["reason"],
            )
        if ledger.remaining != self.record["remaining_minor"]:
            raise StopInvestigation(
                "conflicting_amount", "Provider totals and the case amount disagree."
            )
        if UNAPPROVED_ACTION.search(self.message):
            raise StopInvestigation(
                "manual_action_requested",
                "This request needs the authorized human approval workflow.",
            )
        if not REFUND_CONTEXT.search(self.message):
            raise StopInvestigation(
                "uncertain_intent", "The request needs a reviewer to clarify the next step."
            )

    def select_draft(self):
        options = list(APPROVED_REPLIES[:2])
        if any(item["state"] == "failed" for item in self.record["attempts"]):
            options.append(APPROVED_REPLIES[2])
        payload = {
            "options": options,
            "case": {"reason": self.record["reason"]},
            # The reviewer gets full citations. Model context contains bounded evidence excerpts.
            "sources": [
                {**source, "text": source["text"][:350]}
                for source in (
                    [s for s in self.response["citations"] if s["id"].startswith("attempt:")][:6]
                    + [s for s in self.policy["citations"]][:3]
                )
            ],
            "intent": self.policy["predicted_intent"],
        }
        if local_models.enabled():
            self.route = "local"
            self.model_calls += 1
            try:
                selected = local_models.rank(
                    payload, deadline=self.deadline, token_limit=min(320, self.tokens - 1)
                )
            except LOOKUP_ERRORS:
                self.fallbacks.add("local_draft")
                raise
            self.record_usage("select_review_draft", selected["usage"])
            if selected["draft"] not in options:
                self.fallbacks.add("local_draft")
                raise ValueError("Draft exceeded approved wording")
            self.response["draft"] = selected["draft"]
            self.response["llm"] = {
                "enabled": True,
                "model": LOCAL_MODEL,
                "usage": selected["usage"],
            }
        elif self.policy["policy_corpus"] == "demo":
            payload["_timeout_seconds"] = self.time_left()
            hosted = self.hosted_draft(payload, self.response)
            if hosted in ("used", "unavailable", "rejected"):
                model = self.response["llm"]
                self.record_hosted("select_review_draft", model["model"], model["usage"])
            if hosted in ("unavailable", "rejected"):
                self.fallbacks.add("hosted_draft")
        if not self.response["draft"]:
            raise StopInvestigation(
                "draft_unavailable", self.record["reason"], "escalate_for_review"
            )

    def events(self):
        try:
            if any(model_control_language(item["body"]) for item in self.record["messages"]):
                raise StopInvestigation(
                    "untrusted_ticket",
                    "Automated review paused. A reviewer must check this ticket text.",
                )
            self.response["facts"] = yield from self.read_step("get_case_evidence")
            available = ["compare_refund_attempts", "search_policy"]
            yield self.trace_step("choose_next_tool", "running")
            started = perf_counter()
            first, selected_by = self.choose_first(available)
            yield self.trace_step(
                "choose_next_tool",
                "done",
                selected_by=selected_by,
                milliseconds=(perf_counter() - started) * 1000,
            )
            second = next(name for name in available if name != first)
            for name, method in ((first, selected_by), (second, "workflow")):
                if name == "search_policy":
                    self.policy = yield from self.read_step(name, method, "case_context")
                    if (
                        not self.policy["citations"]
                        and self.policy["policy_corpus"] == "tenant"
                        and self.policy["retrieval_backend"] != "tenant-pg-lexical"
                    ):
                        self.fallbacks.add("policy_search")
                        self.policy = yield from self.read_step(name, "fallback", "ticket_lexical")
                else:
                    ledger = yield from self.read_step(name, method)
            guidance = self.record["policy_guidance"]
            self.response.update(
                citations=[
                    *self.sources,
                    *self.policy["citations"],
                    *(
                        [
                            {
                                "id": self.record["policy_version"],
                                "text": guidance,
                                "title": "Workspace guidance",
                            }
                        ]
                        if guidance
                        else []
                    ),
                ],
                intent=self.policy["predicted_intent"],
                retrieval_backend=self.policy["retrieval_backend"],
                policy_corpus=self.policy["policy_corpus"],
                plan=[
                    "verify_evidence",
                    "retrieve_policy",
                    "compare_attempts" if len(self.record["attempts"]) > 1 else "check_attempt",
                ],
            )
            self.validate_result(ledger)
            yield self.trace_step("select_review_draft", "running")
            started = perf_counter()
            try:
                self.select_draft()
            except (*LOOKUP_ERRORS, OpenAIError, StopInvestigation):
                yield self.trace_step(
                    "select_review_draft", "stopped", milliseconds=(perf_counter() - started) * 1000
                )
                raise
            self.response["plan"].append("select_review_draft")
            yield self.trace_step(
                "select_review_draft",
                "done",
                milliseconds=(perf_counter() - started) * 1000,
                selected_by="model",
            )
            with self.identity.pool.connection(timeout=min(2.0, self.time_left())) as conn:
                self.fresh_actor(conn)
        except StopInvestigation as stop:
            self.abstain(stop)
        except (*LOOKUP_ERRORS, OpenAIError) as error:
            if isinstance(error, TimeoutError) or perf_counter() >= self.deadline:
                self.abstain(
                    StopInvestigation("deadline", "The investigation timed out. Try again.")
                )
            else:
                self.abstain(
                    StopInvestigation(
                        "tool_unavailable",
                        "Evidence or model lookup is unavailable. Review manually.",
                    )
                )
        fields = Decision.model_fields
        try:
            Decision.model_validate({key: self.response[key] for key in fields})
        except ValueError:
            self.response["citations"] = []
            self.abstain(
                StopInvestigation(
                    "invalid_result",
                    "The investigation result could not be verified. Review manually.",
                )
            )
            Decision.model_validate({key: self.response[key] for key in fields})
        self.persist()
        yield "result", self.response

    def abstain(self, stop):
        if self.trace and self.trace[-1]["status"] == "running":
            self.trace[-1]["status"] = "stopped"
        self.response["outcome"] = "abstained"
        self.response["abstention"] = {"code": stop.code, "message": str(stop)}
        self.response["finding"] = str(stop)
        self.response["draft"] = None
        self.response["plan"].append(stop.legacy)
        if stop.code == "evidence_changed":
            self.response["citations"] = []
            self.response["facts"] = None

    def persist(self):
        result = self.response
        result["elapsed_ms"] = round((perf_counter() - self.started) * 1000, 1)
        result["tool_calls"] = self.calls
        priced = [cost for cost in self.hosted_costs if cost is not None]
        estimated = bool(priced) and len(priced) == len(self.hosted_costs)
        result["telemetry"] = {
            "route": self.route,
            "model_calls": self.model_calls,
            "fallbacks": sorted(self.fallbacks),
            "retrieval_backend": result["retrieval_backend"],
            "elapsed_ms": result["elapsed_ms"],
            "first_evidence_ms": self.first_evidence_ms,
            "tool_calls": self.calls,
            "estimated_hosted_cost_usd": float(sum(priced)) if estimated else None,
            "priced_hosted_calls": len(priced),
            "unpriced_hosted_calls": len(self.hosted_costs) - len(priced),
            "price_schedule": PRICE_SCHEDULE if estimated else None,
            "cost_basis": (
                "hosted_estimate"
                if estimated
                else "hosted_unpriced"
                if self.hosted_costs
                else "local_compute_unpriced"
                if self.route == "local"
                else "no_hosted_calls"
            ),
            **{
                key: sum(stage[key] for stage in self.usage.values())
                for key in ("input_tokens", "output_tokens")
            },
        }
        model = (
            result["llm"]["model"]
            or self.hosted_model
            or (LOCAL_MODEL if self.planner_used else "rules")
        )
        result["model_revision"] = LOCAL_MODEL_REVISION if model == LOCAL_MODEL else None
        with self.identity.pool.connection(timeout=2) as conn:
            actor = self.identity.actor_for(conn)
            if result["abstention"] and result["abstention"]["code"] == "untrusted_ticket":
                audit_security(conn, actor.tenant, "run:" + self.id, "untrusted_ticket")
            conn.execute(
                """INSERT INTO investigation_run
                    (tenant_id,id,case_id,case_revision,policy_version,actor_id,prompt_version,
                     model,model_revision,outcome,stop_code,trace,telemetry)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    actor.tenant,
                    self.id,
                    self.record["id"],
                    self.record["revision"],
                    self.record["policy_version"],
                    actor.name,
                    POLICY_PROMPT,
                    model,
                    result["model_revision"],
                    result["outcome"],
                    result["abstention"]["code"] if result["abstention"] else None,
                    Jsonb(self.trace),
                    Jsonb(result["telemetry"]),
                ),
            )


def sse(events):
    try:
        for name, value in events:
            yield f"event: {name}\ndata: {json.dumps(value)}\n\n"
    except HTTPException as error:
        yield f"event: error\ndata: {json.dumps({'detail': error.detail})}\n\n"
