from datetime import datetime
from typing import Annotated, Literal
from unicodedata import category

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

ID = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Amount = Annotated[int, Field(strict=True, gt=0, le=10**12)]
Version = Annotated[int, Field(strict=True, gt=0, le=2**31 - 1)]
State = Literal[
    "review",
    "hold",
    "superseded",
    "escalated",
    "approved",
    "investigating",
    "dispatching",
    "unknown",
    "linked",
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    username: ID
    password: SecretStr = Field(min_length=1, max_length=256)


class Invite(Input):
    username: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{3,32}$")]


class Signup(Invite):
    code: SecretStr = Field(min_length=32, max_length=32)
    password: SecretStr = Field(min_length=15, max_length=256)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value):
        if len(value.get_secret_value().strip()) < 15:
            raise ValueError("Use at least 15 characters")
        return value


class AssistRequest(Input):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1200)]


class Attempt(Input):
    provider_ref: ID
    amount_minor: Amount
    state: Literal["succeeded", "failed", "pending", "unknown"]


class Snapshot(Input):
    event_id: ID
    version: Version
    occurred_at: AwareDatetime
    account_id: ID
    obligation_id: ID
    currency: Literal["INR"]
    verified: bool = Field(strict=True)
    attempts: list[Attempt] = Field(max_length=50)

    @model_validator(mode="after")
    def unique_references(self):
        if len({a.provider_ref for a in self.attempts}) != len(self.attempts):
            raise ValueError("Duplicate attempt reference")
        if self.verified and not self.attempts:
            raise ValueError("Verified snapshots require at least one attempt")
        if not self.verified and self.attempts:
            raise ValueError("An outage cannot replace known attempts")
        return self


class CaseCreate(Input):
    order_id: ID
    ticket_id: ID
    account_id: ID
    obligation_id: ID
    amount_minor: Amount
    currency: Literal["INR"]
    message: Text
    sent_at: AwareDatetime


class Revision(Input):
    revision: Version


class Draft(Revision):
    draft: Text
    policy_version: ID | None = None

    @field_validator("draft")
    @classmethod
    def plain_text(cls, value: str):
        if any(
            category(char) in ("Cc", "Cf") and char not in "\r\n\t\u200c\u200d" for char in value
        ):
            raise ValueError("Draft must use visible plain text")
        return value


class Note(Revision):
    body: Text


class Approval(Revision):
    draft_digest: str = Field(pattern="^[a-f0-9]{64}$")
    policy_version: ID
    target: ID


class Summary(BaseModel):
    id: str
    ticket_id: str
    order_id: str
    account_id: str
    obligation_id: str
    currency: str
    amount_minor: int
    remaining_minor: int | None
    state: State
    revision: int
    reason: str
    assignee: str | None
    updated_at: datetime
    pending: bool
    provider_version: int


class Queue(BaseModel):
    needs_review: int
    exposure: int
    pending_events: int
    items: list[Summary]
    total: int


class Case(Summary):
    draft: str | None
    draft_digest: str | None
    draft_policy_version: str | None = None
    policy_version: str
    policy_guidance: str | None = None
    notes: list[dict]
    messages: list[dict]
    attempts: list[dict]
    events: list[dict]
    history: list[dict]
    actions: list[dict]
