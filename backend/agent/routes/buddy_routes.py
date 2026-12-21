"""Buddies over HTTP — /api/org/buddies* (the administrator's) and /api/me/buddy* (a
person's own).

DERIVED FROM CRADLE-DECISIONS.md #114. Per-user mode only. Parse → call one service →
shape; every rule lives in ``services/buddies/``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agent.authz import Principal
from agent.paging import PageRequest
from agent.routes._paging import page_params
from agent.routes.identity import get_principal
from agent.services import buddies

router = APIRouter()


class SwitchBody(BaseModel):
    on: bool


class BudgetBody(BaseModel):
    calls_per_day: int = Field(ge=0)


@router.get("/api/org/buddies")
def list_buddies(page: PageRequest = Depends(page_params),  # noqa: B008
                 principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    return buddies.list_buddies(principal, page)


@router.get("/api/org/buddies/rules")
def list_buddy_rules(page: PageRequest = Depends(page_params),  # noqa: B008
                     principal: Principal = Depends(get_principal),  # noqa: B008
                     ) -> dict[str, Any]:
    return buddies.list_buddy_rules(principal, page)


@router.put("/api/org/buddies/switches/{scope}/{target_id}")
def set_switch(scope: str, target_id: str, body: SwitchBody,
               principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    return buddies.set_buddy_switch(principal, scope, target_id, body.on)


@router.delete("/api/org/buddies/switches/{scope}/{target_id}")
def clear_switch(scope: str, target_id: str,
                 principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    return buddies.set_buddy_switch(principal, scope, target_id, None)


@router.put("/api/org/buddies/budgets/{scope}/{target_id}")
def set_budget(scope: str, target_id: str, body: BudgetBody,
               principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    return buddies.set_buddy_budget(principal, scope, target_id, body.calls_per_day)


@router.delete("/api/org/buddies/budgets/{scope}/{target_id}")
def clear_budget(scope: str, target_id: str,
                 principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    return buddies.set_buddy_budget(principal, scope, target_id, None)


@router.put("/api/org/buddies/withheld/{group_id}/{capability}", status_code=204)
def withhold_for_group(group_id: str, capability: str,
                       principal: Principal = Depends(get_principal)) -> None:  # noqa: B008
    buddies.withhold_for_group(principal, group_id, capability, True)


@router.delete("/api/org/buddies/withheld/{group_id}/{capability}", status_code=204)
def give_back_for_group(group_id: str, capability: str,
                        principal: Principal = Depends(get_principal)) -> None:  # noqa: B008
    buddies.withhold_for_group(principal, group_id, capability, False)


@router.get("/api/me/buddy")
def my_buddy(principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    return buddies.get_my_buddy(principal)


@router.put("/api/me/buddy/withheld/{capability}", status_code=204)
def withhold(capability: str,
             principal: Principal = Depends(get_principal)) -> None:  # noqa: B008
    buddies.withhold_from_my_buddy(principal, capability, True)


@router.delete("/api/me/buddy/withheld/{capability}", status_code=204)
def give_back(capability: str,
              principal: Principal = Depends(get_principal)) -> None:  # noqa: B008
    buddies.withhold_from_my_buddy(principal, capability, False)
