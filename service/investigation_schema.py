"""Schemas for provider proposals and the evidence returned to the workspace."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from service.models import ID, Input
from service.privacy import APPROVED_REPLIES

Reference = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_:-]{1,220}$")]
Excerpt = Annotated[str, Field(min_length=1, max_length=4300)]


class HostedProposal(Input):
    finding: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    draft: Annotated[str, StringConstraints(min_length=1, max_length=240)]
    citations: Annotated[list[Reference], Field(min_length=1, max_length=9)]

    @model_validator(mode="after")
    def validate_proposal(self):
        if self.draft not in APPROVED_REPLIES or len(set(self.citations)) != len(self.citations):
            raise ValueError("Draft or citations fell outside the allowed result")
        return self


class Source(Input):
    id: Reference
    type: Literal["provider_attempt", "support_message", "policy_pdf"] | None = None
    text: Excerpt
    title: str | None = None
    heading: str | None = None
    state: Literal["succeeded", "failed", "pending", "unknown"] | None = None
    score: Annotated[float, Field(allow_inf_nan=False)] | None = None
    document_id: ID | None = None
    document_key: ID | None = None
    version: Annotated[int, Field(ge=1)] | None = None
    page_number: Annotated[int, Field(ge=1, le=80)] | None = None
    effective_from: str | None = None

    @model_validator(mode="after")
    def validate_pointer(self):
        if self.type == "policy_pdf":
            prefix = f"policy:{self.document_id}:{self.page_number}:"
            if not (
                self.document_id
                and self.version
                and self.page_number
                and self.id.startswith(prefix)
                and self.id.removeprefix(prefix).isdigit()
            ):
                raise ValueError("Policy citation does not match its source page")
        return self


class Abstention(Input):
    code: ID
    message: Excerpt


class Decision(Input):
    case_id: ID
    revision: Annotated[int, Field(ge=1)]
    outcome: Literal["ready", "abstained"]
    finding: Excerpt
    draft: str | None
    citations: list[Source]
    abstention: Abstention | None
    human_review_required: Literal[True]

    @model_validator(mode="after")
    def validate_decision(self):
        if len({item.id for item in self.citations}) != len(self.citations):
            raise ValueError("A citation must appear only once")
        if self.outcome == "ready":
            if self.draft not in APPROVED_REPLIES or self.abstention is not None:
                raise ValueError("Review-ready result needs an approved draft")
        elif self.draft is not None or self.abstention is None:
            raise ValueError("An abstention cannot include a reply")
        return self
