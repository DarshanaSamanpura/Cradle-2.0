"""Scheduled work over HTTP — /api/org/agents/{seat_id}/schedules.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §12.

Per-user mode only. Parse → call one service → shape; every rule lives in
``services/org_schedules/``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agent.authz import Principal
from agent.paging import PageRequest
from agent.routes._paging import page_params
from agent.routes.identity import get_principal
from agent.services import org_schedules

router = APIRouter()


class ScheduleBody(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    #: An RFC 5545 rule, e.g. FREQ=WEEKLY;BYDAY=MO;BYHOUR=8 — or ``at``, not both.
    rrule: str | None = Field(default=None, max_length=300)
    #: One time, ISO 8601; without an offset it is wall-clock time in ``timezone``.
    at: str | None = Field(default=None, max_length=64)
    timezone: str | None = Field(default=None, max_length=64)


class ScheduleChangesBody(BaseModel):
    instruction: str | None = Field(default=None, min_length=1, max_length=2000)
    rrule: str | None = Field(default=None, max_length=300)
    at: str | None = Field(default=None, max_length=64)
    timezone: str | None = Field(default=None, max_length=64)


@router.post("/api/org/agents/{seat_id}/schedules", status_code=201)
def create_schedule(seat_id: str, body: ScheduleBody,
                    principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    spec = org_schedules.ScheduleSpec(instruction=body.instruction, rrule=body.rrule,
                                      at=body.at, timezone=body.timezone)
    return org_schedules.create_schedule(principal, seat_id, spec)


@router.get("/api/org/agents/{seat_id}/schedules")
def list_schedules(
    seat_id: str,
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return org_schedules.list_schedules(principal, seat_id, page)


@router.patch("/api/org/agents/{seat_id}/schedules/{schedule_id}")
def update_schedule(seat_id: str, schedule_id: str, body: ScheduleChangesBody,
                    principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    changes = org_schedules.ScheduleChanges(instruction=body.instruction, rrule=body.rrule,
                                            at=body.at, timezone=body.timezone)
    return org_schedules.update_schedule(principal, seat_id, schedule_id, changes)


@router.delete("/api/org/agents/{seat_id}/schedules/{schedule_id}", status_code=204)
def delete_schedule(seat_id: str, schedule_id: str,
                    principal: Principal = Depends(get_principal)) -> None:  # noqa: B008
    org_schedules.delete_schedule(principal, seat_id, schedule_id)
