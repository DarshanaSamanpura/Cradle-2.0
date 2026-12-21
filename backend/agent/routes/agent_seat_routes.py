"""Agent seats over HTTP — /api/org/agents/*.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §3–§4.

Per-user mode only. Parse → call one service → shape; every rule lives in
``services/agent_seats/``, and refusals leave as 403 / 404 / 409 through
``routes/errors.py``.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agent import setup_assistant
from agent.authz import Principal
from agent.paging import PageRequest
from agent.routes._paging import page_params
from agent.routes.identity import get_principal
from agent.services import agent_seats

router = APIRouter()


class AgentSeatCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    reports_to: str | None = None
    #: Business agent or system agent (CRADLE-DECISIONS.md #61) — a label.
    layer: Literal["business", "system"] = "business"
    #: Its job — the standing instruction its model works from (#66).
    description: str | None = Field(default=None, max_length=4000)


class LayerBody(BaseModel):
    layer: Literal["business", "system"]


class DescriptionBody(BaseModel):
    description: str = Field(max_length=4000)


class AgentSeatMove(BaseModel):
    reports_to: str


class BudgetBody(BaseModel):
    cap: float | None
    warn_at: float = 0.8


class StopBody(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class ComputeAtCap(BaseModel):
    #: ``stop``, ``measure``, or null to follow the application's ``COMPUTE_AT_CAP``.
    at_cap: Literal["stop", "measure"] | None


class SubscriptionBody(BaseModel):
    event_key: str
    filter: str | None = None
    filter_description: str | None = None
    pile: str | None = None
    stuck_after_hours: int | None = None


class ItemDeadline(BaseModel):
    hours: int


class SetupTurnBody(BaseModel):
    speaker: Literal["person", "assistant"]
    text: str = Field(min_length=1, max_length=4000)


class SetupTurnsBody(BaseModel):
    turns: list[SetupTurnBody] = Field(min_length=1, max_length=80)
    #: Proposals accepted in this conversation, not yet applied (CRADLE-DECISIONS.md #70).
    pending: list[dict[str, Any]] = Field(default_factory=list, max_length=40)


class DelegationCondition(BaseModel):
    condition: str = Field(min_length=1, max_length=2000)
    description: str = Field(min_length=1, max_length=500)


@router.get("/api/org/agents")
def list_agent_seats(
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.list_agent_seats(principal, page)


@router.post("/api/org/agents", status_code=201)
def create_agent_seat(
    body: AgentSeatCreate, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.create_agent_seat(principal, body.title, body.reports_to, body.layer,
                                         body.description)


@router.get("/api/org/agents/{seat_id}")
def get_agent_seat(
    seat_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.get_agent_seat(principal, seat_id)


@router.get("/api/org/agents/{seat_id}/briefing")
def get_agent_seat_briefing(
    seat_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, str]:
    return agent_seats.agent_seat_briefing(principal, seat_id)


@router.get("/api/org/agents/{seat_id}/activity")
def get_agent_seat_activity(
    seat_id: str, days: int = 7, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.agent_seat_activity(principal, seat_id, days)


@router.get("/api/org/agents/{seat_id}/runs")
def list_agent_seat_runs(
    seat_id: str,
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.list_agent_runs(principal, seat_id, page)


@router.get("/api/org/agents/{seat_id}/move-preview")
def preview_move(
    seat_id: str, reports_to: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.preview_agent_seat_move(principal, seat_id, reports_to)


@router.post("/api/org/agents/{seat_id}/move")
def move_agent_seat(
    seat_id: str, body: AgentSeatMove, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.move_agent_seat(principal, seat_id, body.reports_to)


@router.put("/api/org/agents/{seat_id}/layer")
def set_agent_layer(
    seat_id: str, body: LayerBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.set_agent_layer(principal, seat_id, body.layer)


@router.put("/api/org/agents/{seat_id}/description")
def set_agent_description(
    seat_id: str, body: DescriptionBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.set_agent_description(principal, seat_id, body.description)


@router.delete("/api/org/agents/{seat_id}", status_code=204)
def retire_agent_seat(
    seat_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    agent_seats.retire_agent_seat(principal, seat_id)


@router.put("/api/org/agents/{seat_id}/delegations/{capability}", status_code=204)
def delegate(
    seat_id: str, capability: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    agent_seats.delegate(principal, seat_id, capability)


@router.delete("/api/org/agents/{seat_id}/delegations/{capability}", status_code=204)
def revoke_delegation(
    seat_id: str, capability: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    agent_seats.revoke_delegation(principal, seat_id, capability)


@router.put("/api/org/agents/{seat_id}/delegations/{capability}/condition")
def set_condition(
    seat_id: str, capability: str, body: DelegationCondition,
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.set_delegation_condition(principal, seat_id, capability,
                                                body.condition, body.description)


@router.delete("/api/org/agents/{seat_id}/delegations/{capability}/condition")
def clear_condition(
    seat_id: str, capability: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.set_delegation_condition(principal, seat_id, capability, None)


@router.put("/api/org/agents/{seat_id}/deadline")
def set_deadline(
    seat_id: str, body: ItemDeadline, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.set_item_deadline(principal, seat_id, body.hours)


@router.put("/api/org/agents/{seat_id}/budgets/{metric}/{period}")
def set_budget(
    seat_id: str, metric: str, period: str, body: BudgetBody,
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    """Set a budget — or, with ``cap`` null, remove it."""
    return agent_seats.set_budget(principal, seat_id, metric, period, body.cap, body.warn_at)


@router.post("/api/org/agents/{seat_id}/stop")
def stop_agent(
    seat_id: str, body: StopBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.stop_agent(principal, seat_id, body.reason)


@router.post("/api/org/agents/{seat_id}/resume")
def resume_agent(
    seat_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.resume_agent(principal, seat_id)


@router.post("/api/org/tenant/agents/stop")
def stop_tenant_agents(
    body: StopBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.stop_tenant_agents(principal, body.reason)


@router.post("/api/org/tenant/agents/resume")
def resume_tenant_agents(
    principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.resume_tenant_agents(principal)


@router.put("/api/org/agents/{seat_id}/compute-at-cap")
def set_compute_at_cap(
    seat_id: str, body: ComputeAtCap, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    """What the seat does at its tokens cap — or, with null, what the application says."""
    return agent_seats.set_compute_at_cap(principal, seat_id, body.at_cap)


@router.get("/api/org/spend")
def read_spend(
    period: str = "month", principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.read_spend(principal, period)


@router.post("/api/org/agents/{seat_id}/subscriptions", status_code=201)
def subscribe(
    seat_id: str, body: SubscriptionBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.subscribe(principal, seat_id, body.event_key, body.filter,
                                 body.filter_description, body.pile, body.stuck_after_hours)


@router.delete("/api/org/agents/{seat_id}/subscriptions/{event_key}")
def unsubscribe(
    seat_id: str, event_key: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.unsubscribe(principal, seat_id, event_key)


@router.get("/api/org/setup-assistant")
def setup_assistant_status(
    principal: Principal = Depends(get_principal),  # noqa: B008 — signed in, no capability
) -> dict[str, bool]:
    """Whether agent seats can be set up by conversation here."""
    return {"installed": setup_assistant.installed()}


@router.post("/api/org/agents/{seat_id}/conversation")
def converse(
    seat_id: str, body: SetupTurnsBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    """One turn with the setup assistant: its reply and at most one checked proposal."""
    turns = [setup_assistant.Turn(t.speaker, t.text) for t in body.turns]
    return agent_seats.converse(principal, seat_id, turns, body.pending)
