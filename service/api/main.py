"""Authenticated workspace plus a public synthetic sample."""

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, NonNegativeInt, PositiveInt

from service.api.app import create_app


class Event(BaseModel):
    id: str
    at: datetime
    source: Literal["Support", "Provider"]
    detail: str


class Scenario(BaseModel):
    key: str
    label: str
    replacement_minor: NonNegativeInt | None
    remaining_minor: NonNegativeInt | None
    expected: Literal["review", "superseded", "hold"]
    reason: str


class Preview(BaseModel):
    synthetic: Literal[True]
    tenant: str
    account: str
    ticket: str
    order: str
    obligation: str
    currency: Literal["INR"]
    amount_minor: PositiveInt
    events: list[Event]
    scenarios: list[Scenario]


case = Preview.model_validate_json(
    (Path(__file__).resolve().parents[2] / "fixtures" / "0482.json").read_bytes()
)
app = create_app()


@app.get("/healthz")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "local"}


@app.get("/v1/preview/0482")
def read_preview() -> Preview:
    """Return fixed acceptance examples, never customer data or a live payment decision."""
    return case
