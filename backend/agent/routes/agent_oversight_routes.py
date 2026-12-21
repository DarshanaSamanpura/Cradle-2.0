"""Overseeing an agent seat's actions over HTTP — the dry run and its corrections.

DERIVED FROM CRADLE-DECISIONS.md #94, #96. Per-user mode only. Parse → call one
service → shape; the rules live in ``services/agent_seats/``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agent.authz import Principal
from agent.paging import PageRequest
from agent.routes._paging import page_params
from agent.routes.identity import get_principal
from agent.services import agent_seats

router = APIRouter()


class DryRunBody(BaseModel):
    capability: str = Field(min_length=1, max_length=200)
    arguments: dict[str, Any] = Field(default_factory=dict)


@router.post("/api/org/agents/{seat_id}/dry-run")
def dry_run(
    seat_id: str, body: DryRunBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    """Would this agent seat be allowed to make this call now? Nothing is done."""
    return agent_seats.dry_run(principal, seat_id, body.capability, body.arguments)


@router.get("/api/org/agents/{seat_id}/corrections")
def list_corrections(
    seat_id: str, page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    """What people corrected in this agent seat's proposals, newest first."""
    return agent_seats.list_corrections(principal, seat_id, page)


@router.post("/api/org/agents/{seat_id}/corrections/{correction_id}/withdraw")
def withdraw_correction(
    seat_id: str, correction_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    """Stop teaching the agent this correction; it stays on record."""
    return agent_seats.withdraw_correction(principal, seat_id, correction_id)
