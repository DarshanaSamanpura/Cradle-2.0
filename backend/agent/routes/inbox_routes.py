"""The inbox over HTTP — /api/inbox/*, and pre-authorizing an agent seat.

DERIVED FROM docs/reference/INBOX.md §5 and §9.

Per-user mode only. Parse → call one service → shape. A stale version is a 409
from the service: the person is shown the current proposal and decides again.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agent.authz import Principal
from agent.paging import PageRequest
from agent.routes._paging import page_params
from agent.routes.identity import get_principal
from agent.services import agent_seats, inbox

router = APIRouter()


class DecisionBody(BaseModel):
    decision: Literal["approve", "correct", "reject", "take_over"]
    version: int | None = None
    arguments: dict[str, Any] | None = None
    note: str | None = Field(default=None, max_length=2000)
    #: Teach the agent what you corrected (CRADLE-DECISIONS.md #96) — untick for a one-off.
    teach: bool = True


class MessageBody(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    version_seen: int | None = None


class PreauthorizedBody(BaseModel):
    preauthorized: bool
    #: A rule: act without asking only while it holds (CRADLE-DECISIONS.md #95).
    when: str | None = Field(default=None, max_length=2000)
    when_description: str | None = Field(default=None, max_length=500)


@router.get("/api/inbox")
def list_items(
    state: str = "open",
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    """Items in ``state`` (``open`` by default), a page at a time; ``all`` lists
    every state. ``total`` counts them all."""
    return inbox.list_items(principal, None if state == "all" else state, page)


@router.get("/api/inbox/{item_id}")
def get_item(item_id: str, principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    return inbox.get_item(principal, item_id)


@router.post("/api/inbox/{item_id}/decision")
def decide(
    item_id: str, body: DecisionBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return inbox.decide_item(principal, item_id, body.decision, body.version, body.arguments,
                             body.note, body.teach)


@router.post("/api/inbox/{item_id}/messages", status_code=201)
def post_message(
    item_id: str, body: MessageBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    """The person's own words, through their authenticated session — the only
    message the approval classifier ever reads."""
    return inbox.post_message(principal, item_id, body.body, body.version_seen)


@router.put("/api/org/agents/{seat_id}/delegations/{capability}/preauthorized")
def set_preauthorized(
    seat_id: str, capability: str, body: PreauthorizedBody,
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.set_preauthorized(principal, seat_id, capability, body.preauthorized,
                                         body.when, body.when_description)
