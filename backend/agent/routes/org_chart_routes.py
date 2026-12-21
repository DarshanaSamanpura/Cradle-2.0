"""The organization chart over HTTP — /api/org/*.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §2–§3.

Per-user mode only. Parse → call one service → shape. Every rule — the
capability, chart reach, the escalation rule on appointments — lives in
``services/org_chart/``, and refusals leave as 403 / 404 / 409 through
``routes/errors.py``. Binding a group to a position is the existing
``PUT /api/admin/groups/{id}/members/{position_id}``: a position is a principal.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from agent.authz import Principal
from agent.paging import PageRequest
from agent.routes._paging import page_params
from agent.routes.identity import get_principal
from agent.services import org_chart

router = APIRouter()


class PositionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    reports_to: str | None = None


class PositionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    reports_to: str | None = None


class TemplateImport(BaseModel):
    attach_to: str | None = None
    branch: str | None = None


@router.get("/api/org/templates")
def list_templates(
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return org_chart.list_templates(principal, page)


@router.get("/api/org/templates/{key}")
def get_template(
    key: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return org_chart.get_template(principal, key)


@router.post("/api/org/templates/{key}/import", status_code=201)
def import_template(
    key: str, body: TemplateImport, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return org_chart.import_template(principal, key, body.attach_to, body.branch)


@router.get("/api/org/chart")
def chart(
    include_retired: bool = False, principal: Principal = Depends(get_principal)  # noqa: B008
) -> list[dict[str, Any]]:
    return org_chart.get_chart(principal, include_retired)


@router.post("/api/org/positions", status_code=201)
def create_position(
    body: PositionCreate, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return org_chart.create_position(principal, body.title, body.reports_to)


@router.patch("/api/org/positions/{position_id}")
def update_position(
    position_id: str, body: PositionUpdate,
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    """Rename, move, or both — each its own capability, checked separately."""
    result: dict[str, Any] = {"id": position_id}
    if body.title is not None:
        result |= org_chart.rename_position(principal, position_id, body.title)
    if body.reports_to is not None:
        result |= org_chart.move_position(principal, position_id, body.reports_to)
    return result


@router.delete("/api/org/positions/{position_id}", status_code=204)
def retire_position(
    position_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    org_chart.retire_position(principal, position_id)


@router.put("/api/org/positions/{position_id}/system-administrator")
def mark_system_administrator(
    position_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return org_chart.mark_system_administrator(principal, position_id)


@router.get("/api/org/people")
def find_people(
    q: str | None = Query(default=None, max_length=200),  # noqa: B008
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    """People you could appoint: email and positions held, never groups."""
    return org_chart.find_people(principal, q, page)


@router.put("/api/org/positions/{position_id}/holders/{holder_id}", status_code=201)
def appoint(
    position_id: str, holder_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return org_chart.appoint_holder(principal, position_id, holder_id)


@router.delete("/api/org/positions/{position_id}/holders/{holder_id}", status_code=204)
def end_holding(
    position_id: str, holder_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    org_chart.end_holding(principal, position_id, holder_id)
