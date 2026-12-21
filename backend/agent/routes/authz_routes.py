"""Authorization over HTTP — your own entitlements, and the admin catalogs.

DERIVED FROM docs/reference/AUTHORIZATION.md ("The HTTP surface").

Per-user mode only. Each handler is parse → call one service → shape: the
services enforce the capability, and a refusal surfaces as 403 through
``routes/errors.py``. Reading your *own* entitlements is not a capability —
what you may do is not something you need permission to know — so that one
handler reads the resolved principal directly.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agent.authz import Principal
from agent.authz.permissions import Permissions, Predicate, RowFilter
from agent.paging import PageRequest
from agent.routes._paging import page_params
from agent.routes.identity import get_principal
from agent.services import authz_admin

router = APIRouter()


def _predicate(p: Predicate) -> dict[str, Any]:
    return {"field": p.field, "op": p.op, "value": p.value}


def _row_filter(f: RowFilter) -> dict[str, Any]:
    return {
        "any_of": [[_predicate(p) for p in conjunction] for conjunction in f.alternatives],
        "all_of": [_predicate(p) for p in f.required],
    }


def _entitlements(principal: Principal, permissions: Permissions) -> dict[str, Any]:
    return {
        "principal_id": principal.id,
        "kind": principal.kind,
        "acting_for": principal.acts_for,
        "seat_id": principal.seat_id,
        "tenant_id": principal.tenant_id,
        "capabilities": sorted(permissions.capabilities),
        "denied_columns": {r: sorted(c) for r, c in sorted(permissions.denied_columns.items())},
        "row_filters": {r: _row_filter(f) for r, f in sorted(permissions.row_filters.items())},
    }


@router.get("/api/me/entitlements")
def my_entitlements(principal: Principal = Depends(get_principal)) -> dict[str, Any]:  # noqa: B008
    """What the caller may do — so a frontend can hide or disable the rest."""
    return _entitlements(principal, principal.permissions or Permissions())


@router.get("/api/admin/capabilities")
def admin_capabilities(
    q: str | None = Query(default=None, max_length=200),  # noqa: B008
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return authz_admin.list_capabilities(principal, q, page)


@router.get("/api/admin/capabilities/{key}")
def admin_capability(
    key: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    """One capability in full: declaration, events, granting groups, siblings."""
    return authz_admin.get_capability(principal, key)


@router.get("/api/admin/events")
def admin_events(
    q: str | None = Query(default=None, max_length=200),  # noqa: B008
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return authz_admin.list_events(principal, q, page)


@router.get("/api/admin/events/{key}")
def admin_event(
    key: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    """One event type: its source, what it carries, and who may subscribe."""
    return authz_admin.get_event(principal, key)


@router.get("/api/admin/tools")
def admin_tools(
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    """The agent's tools — the SDK's memory tools and the project's own."""
    return authz_admin.list_tools(principal, page)


@router.get("/api/admin/groups")
def admin_groups(
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    return authz_admin.list_groups(principal, page)


@router.get("/api/admin/groups/{group_id}")
def admin_group(
    group_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return authz_admin.get_group(principal, group_id)


@router.get("/api/admin/principals")
def admin_principals(
    q: str | None = Query(default=None, max_length=200),  # noqa: B008
    page: PageRequest = Depends(page_params),  # noqa: B008
    principal: Principal = Depends(get_principal),  # noqa: B008
) -> dict[str, Any]:
    """Your tenant's principals, a page at a time, optionally by email prefix."""
    return authz_admin.list_principals(principal, q, page)


@router.get("/api/admin/principals/{principal_id}")
def admin_principal(
    principal_id: str, principal: Principal = Depends(get_principal)  # noqa: B008
) -> dict[str, Any]:
    return authz_admin.get_principal_detail(principal, principal_id)
