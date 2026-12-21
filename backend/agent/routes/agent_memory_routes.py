"""An agent seat's memory instructions over HTTP — /api/org/agents/{id}/memory.

DERIVED FROM CRADLE-DECISIONS.md #106. Per-user mode only. Parse → call one
service → shape; refusals leave as 403 / 404 / 422 through ``routes/errors.py``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agent.authz import Principal
from agent.routes.identity import get_principal
from agent.seats.memory import PART_MAX
from agent.services import agent_seats

router = APIRouter()


class MemoryBody(BaseModel):
    """The four parts; one left out is empty."""

    remember: str = Field(default="", max_length=PART_MAX)
    never_remember: str = Field(default="", max_length=PART_MAX)
    link_to: str = Field(default="", max_length=PART_MAX)
    look_first: str = Field(default="", max_length=PART_MAX)


@router.put("/api/org/agents/{seat_id}/memory")
def set_agent_memory(
    seat_id: str, body: MemoryBody, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.set_agent_memory(principal, seat_id, body.model_dump())


@router.post("/api/org/agents/{seat_id}/memory/draft")
def draft_agent_memory(
    seat_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return agent_seats.draft_agent_memory(principal, seat_id)
