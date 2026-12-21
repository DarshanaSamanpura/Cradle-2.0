"""The work as a workflow over HTTP — /api/process/*.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §9. Per-user mode only; data
for the process map, case view and bottleneck screens of the frontend phase.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from agent.authz import Principal
from agent.routes.identity import get_principal
from agent.services import process

router = APIRouter()


@router.get("/api/process/map")
def process_map(principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    return process.get_process_map(principal)


@router.get("/api/process/cases/{case_ref}")
def case(case_ref: str, principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    """``case_ref`` is ``<resource>:<id>``, e.g. ``invoice:4471``."""
    return process.get_case(principal, case_ref)


@router.get("/api/process/bottlenecks")
def bottlenecks(principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    return process.get_bottlenecks(principal)
