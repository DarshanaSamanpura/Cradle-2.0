"""Authorization administration over HTTP — the write side.

DERIVED FROM docs/reference/AUTHORIZATION.md §6a ("Administration without
escalation").

Per-user mode only. Parse → call one service → shape. Every rule lives in the
services — capability checks in ``@requires``, the escalation rule in
``services/authz_admin/_reach.py`` — so an agent tool calling the same functions
gets the same answers. Refusals arrive here as domain exceptions and leave as
403 / 404 / 409 / 422 through ``routes/errors.py``.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agent.authz import Principal
from agent.paging import PageRequest
from agent.routes._paging import page_params
from agent.routes.identity import get_principal
from agent.services import authz_admin

router = APIRouter()


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class GroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class InvitationCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    days: int = Field(default=7, ge=1, le=30)


class RestrictionCreate(BaseModel):
    scope: Literal["group", "principal"]
    target_id: str
    resource: str
    denied_columns: list[str] = Field(default_factory=list)
    row_predicate: dict[str, Any] | None = None


@router.post("/api/admin/groups", status_code=201)
def create_group(
    body: GroupCreate, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return authz_admin.create_group(principal, body.name, body.description)


@router.patch("/api/admin/groups/{group_id}")
def update_group(
    group_id: str, body: GroupUpdate, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return authz_admin.update_group(principal, group_id, name=body.name,
                                    description=body.description)


@router.delete("/api/admin/groups/{group_id}", status_code=204)
def delete_group(group_id: str, principal: Principal = Depends(get_principal)) -> None:  # noqa: B008
    authz_admin.delete_group(principal, group_id)


@router.put("/api/admin/groups/{group_id}/capabilities/{capability}", status_code=204)
def grant_capability(
    group_id: str, capability: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    authz_admin.grant_capability(principal, group_id, capability)


@router.delete("/api/admin/groups/{group_id}/capabilities/{capability}", status_code=204)
def revoke_capability(
    group_id: str, capability: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    authz_admin.revoke_capability(principal, group_id, capability)


@router.put("/api/admin/groups/{group_id}/members/{member_id}", status_code=204)
def add_member(
    group_id: str, member_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    authz_admin.add_member(principal, group_id, member_id)


@router.delete("/api/admin/groups/{group_id}/members/{member_id}", status_code=204)
def remove_member(
    group_id: str, member_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    authz_admin.remove_member(principal, group_id, member_id)


@router.post("/api/admin/invitations", status_code=201)
def create_invitation(
    body: InvitationCreate, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return authz_admin.create_invitation(principal, body.email, body.days)


@router.get("/api/admin/invitations")
def list_invitations(
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return authz_admin.list_invitations(principal, page)


@router.delete("/api/admin/invitations/{invitation_id}", status_code=204)
def revoke_invitation(
    invitation_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    authz_admin.revoke_invitation(principal, invitation_id)


@router.post("/api/admin/restrictions", status_code=201)
def create_restriction(
    body: RestrictionCreate, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    spec = authz_admin.RestrictionSpec(
        scope=body.scope, target_id=body.target_id, resource=body.resource,
        denied_columns=tuple(body.denied_columns), row_predicate=body.row_predicate,
    )
    return authz_admin.create_restriction(principal, spec)


@router.delete("/api/admin/restrictions/{restriction_id}", status_code=204)
def delete_restriction(
    restriction_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> None:
    authz_admin.delete_restriction(principal, restriction_id)
