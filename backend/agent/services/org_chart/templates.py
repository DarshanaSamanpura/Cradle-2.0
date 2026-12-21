"""Organization chart templates — reading them, and importing one into the chart.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §1 ("The enterprise this points
to") and DEVELOPMENT_PLAN Major Task 2b.

Importing **copies**: every template position becomes an ordinary position or
agent seat, created exactly as ``create_position`` and ``create_agent_seat``
create them, carrying its job description and a ``template_ref`` saying where it
came from. Nothing links back, so a template improved later never restructures
an organization already running on it. The whole template or one branch of it
is imported, beneath a human seat the caller manages — or, for a caller outside
the chart, as the chart's root. All or nothing, in one transaction.

Templates suggest groups by name; they are returned, not created, since an
empty group grants nothing and the project decides what each one may do.

The template's System Administrator is marked on the chart when it is imported
and the company has none marked yet (CRADLE-DECISIONS.md #98); importing a
second template, or a branch without it, leaves the existing mark alone.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent import paging
from agent.authz import Principal, requires
from agent.org_templates import Template, TemplateError, TemplatePosition, load_templates
from agent.paging import Page, PageRequest
from agent.seats import screen_assistant
from agent.services.authz_admin._shared import require_human, tenant_of
from agent.services.errors import NotFound, Refused
from agent.services.org_chart._chart import human_seat, lock_chart, require_within_seat
from agent.services.org_chart._rows import open_agent_seat, open_position
from agent.transactions import connection, transactional


def _template(key: str) -> Template:
    template = load_templates().get(key)
    if template is None:
        raise NotFound("template", key)
    return template


def _position(p: TemplatePosition) -> dict[str, Any]:
    return {
        "key": p.key, "title": p.title, "description": p.description,
        "reports_to": p.reports_to, "seat_type": p.seat_type, "pattern": p.pattern,
        "layer": p.layer, "system_administrator": p.system_administrator,
        "responsibilities": list(p.responsibilities), "suggested_groups": list(p.groups),
    }


@requires("org_template:list", risk="read")
def list_templates(principal: Principal, page: PageRequest | None = None) -> Page:
    """The organization chart templates available, one per business domain, a
    page at a time by name."""
    found = sorted((
        {"key": t.key, "name": t.name, "version": t.version, "description": t.description,
         "positions": len(t.positions),
         "agent_seats": sum(p.seat_type == "agent" for p in t.positions)}
        for t in load_templates().values()), key=_by_name)
    return paging.page_list(found, page or PageRequest(), _by_name)


def _by_name(template: Any) -> list[Any]:
    return [template["name"], template["key"]]


@requires("org_template:read", risk="read")
def get_template(principal: Principal, key: str) -> dict[str, Any]:
    """One template in full: every position with its job description,
    responsibilities, suggested groups and, for agent seats, its work pattern."""
    template = _template(key)
    return {"key": template.key, "name": template.name, "version": template.version,
            "description": template.description,
            "positions": [_position(p) for p in template.positions]}


def _branch(template: Template, branch: str | None) -> list[TemplatePosition]:
    try:
        return template.branch(branch or template.root.key)
    except TemplateError:
        raise NotFound("template position", str(branch)) from None


def _require_agent_creation(principal: Principal, positions: list[TemplatePosition]) -> None:
    permissions = principal.permissions
    if any(p.seat_type == "agent" for p in positions) and not (
            permissions is not None and permissions.allows("org_agent:create")):
        raise Refused("this template opens agent seats, which needs org_agent:create")


@requires("org_template:import", risk="write", audit_fields=("template", "branch", "created"))
@transactional
def import_template(principal: Principal, key: str, attach_to: str | None = None,
                    branch: str | None = None) -> dict[str, Any]:
    """Copy a template — or one ``branch`` of it — into the chart beneath
    ``attach_to``, a human seat you manage; with no ``attach_to``, as the chart's
    root. Positions arrive vacant and agent seats with nothing delegated. The
    template's System Administrator is marked unless the company has one."""
    require_human(principal)
    template = _template(key)
    positions = _branch(template, branch)
    _require_agent_creation(principal, positions)
    created: list[dict[str, Any]] = []
    with connection().cursor() as cur:
        lock_chart(cur, principal)
        parent = None if attach_to is None else human_seat(
            cur, principal, attach_to, "import a template beneath it")
        require_within_seat(cur, principal, parent, "import a template there")
        ids: dict[str, uuid.UUID] = {}
        for p in positions:
            under = parent if p is positions[0] else ids[str(p.reports_to)]
            ids[p.key] = _open(cur, principal, p, under, f"{template.ref}:{p.key}")
            created.append({"key": p.key, "id": str(ids[p.key]), "title": p.title,
                            "seat_type": p.seat_type, "suggested_groups": list(p.groups)})
        marked = _mark_administrator(cur, principal, template, ids)
    return {"template": template.ref, "branch": positions[0].key, "created": created,
            "system_administrator": marked}


def _mark_administrator(cur: Any, principal: Principal, template: Template,
                        ids: dict[str, uuid.UUID]) -> str | None:
    """Mark the template's System Administrator if this import opened it and the
    company has none marked — its key, or None."""
    key = template.system_administrator.key
    if key not in ids:
        return None
    cur.execute("SELECT 1 FROM positions WHERE system_administrator "
                "AND tenant_id IS NOT DISTINCT FROM %s", (tenant_of(principal),))
    if cur.fetchone() is not None:
        return None
    cur.execute("UPDATE positions SET system_administrator = true WHERE id = %s", (ids[key],))
    screen_assistant.open_beneath(cur, ids[key], tenant_of(principal))
    return key


def _open(cur: Any, principal: Principal, p: TemplatePosition, under: uuid.UUID | None,
          ref: str) -> uuid.UUID:
    if p.seat_type == "agent":
        if under is None:
            raise Refused("an agent seat cannot be the root of the chart")
        seat = open_agent_seat(cur, principal, under, p.title, description=p.description,
                               template_ref=ref, layer=p.layer)
        return uuid.UUID(seat["id"])
    return open_position(cur, principal, p.title, under, description=p.description,
                         template_ref=ref)
