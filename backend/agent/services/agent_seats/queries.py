"""Reading the agent seats you manage."""

from __future__ import annotations

import uuid
from typing import Any

from agent import paging
from agent.authz import Principal, compute, declarations, requires
from agent.authz.decisions import resolve_subject
from agent.paging import Page, PageRequest
from agent.seats import control
from agent.seats.piles import described as described_piles
from agent.services.agent_seats._manage import (
    implicit_seat,
    managed_agent_seat,
    parent_permissions,
)
from agent.services.agent_seats.budgets import _budget_rows
from agent.services.agent_seats.subscriptions import (
    _event_descriptions,
    _subscribable,
    _subscription_rows,
)
from agent.services.authz_admin._shared import require_human
from agent.transactions import connection, transactional

_SEATS = (
    "SELECT p.id, p.title, p.reports_to, p.fabric_name, p.layer, p.description, p.memory, "
    "  (SELECT h.holder_id FROM position_holders h WHERE h.position_id = p.id "
    "   AND h.until IS NULL LIMIT 1) AS agent_id, "
    "  COALESCE((SELECT array_agg(f.key ORDER BY f.key) FROM delegations d "
    "   JOIN system_functions f ON f.id = d.function_id "
    "   WHERE d.seat_id = p.id AND d.revoked_at IS NULL), '{}') AS delegated, "
    "  COALESCE((SELECT json_object_agg(f.key, json_build_object("
    "     'condition', d.condition, 'description', d.condition_description)) "
    "   FROM delegations d JOIN system_functions f ON f.id = d.function_id "
    "   WHERE d.seat_id = p.id AND d.revoked_at IS NULL AND d.condition IS NOT NULL), "
    "   '{}'::json) AS limits, "
    "  NOT (p.stopped_at IS NULL AND NOT EXISTS (SELECT 1 FROM tenants st "
    "   WHERE st.id = p.tenant_id AND st.agents_stopped_at IS NOT NULL)) AS stopped{keys} "
    "FROM positions p WHERE p.seat_type = 'agent' AND p.retired_at IS NULL "
)


_BY_TITLE = (("p.title", "text"), ("p.id", "uuid"))


def _seat(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "title": row["title"],
        "reports_to": str(row["reports_to"]),
        "agent_id": None if row["agent_id"] is None else str(row["agent_id"]),
        "fabric_name": row["fabric_name"],
        "layer": row["layer"],
        "description": row["description"],
        "memory": row["memory"],
        "delegated": list(row["delegated"]),
        "limits": dict(row["limits"]),
        "stopped": bool(row["stopped"]),
    }


@requires("org_agent:list", risk="read")
@transactional
def list_agent_seats(principal: Principal, page: PageRequest | None = None) -> Page:
    """The agent seats you manage, a page at a time, by title: beneath your seat,
    or — holding no seat — your own. Never your buddy: Cradle keeps it, and it has
    a place of its own (``/api/me/buddy``, CRADLE-DECISIONS.md #114)."""
    require_human(principal)
    page = page or PageRequest()
    with connection().cursor() as cur:
        if principal.seat_id is not None:
            top = uuid.UUID(principal.seat_id)
        else:
            own = implicit_seat(cur, principal, create=False)
            if own is None:
                return {"items": [], "next_cursor": None}
            top = own
        rest, rest_params = paging.tail(_BY_TITLE, page)
        cur.execute(
            "WITH RECURSIVE below(id) AS (SELECT id FROM positions WHERE reports_to = %s "
            "  UNION SELECT p.id FROM positions p JOIN below ON p.reports_to = below.id) "
            + _SEATS.replace("{keys}", paging.sort_keys(_BY_TITLE))  # nosec B608
            + "AND p.id IN (SELECT id FROM below) "
            "AND p.seat_kind IS DISTINCT FROM 'buddy'" + rest,  # its own place: /api/me/buddy
            (top, *rest_params),
        )
        return paging.page_of(cur.fetchall(), page, paging.row_key, _seat)


@requires("org_agent:read", risk="read", entity="seat_id")
@transactional
def get_agent_seat(principal: Principal, seat_id: str) -> dict[str, Any]:
    """One agent seat you manage: what is delegated, what it can actually do now,
    what the seat above could still give it, and what it could be subscribed to."""
    return _seat_detail(principal, seat_id)


def _asking(delegated: list[str]) -> dict[str, Any]:
    """Each delegated capability's risk class and whether it may be pre-approved —
    what a screen needs to say how the agent asks, and where a rule can go (#95)."""
    specs = declarations()
    return {key: {"risk_class": None if (spec := specs.get(key)) is None else spec.risk,
                  "preauthorizable": spec is not None and spec.risk == "external"
                  and spec.preauthorizable}
            for key in delegated}


def _preauthorized(cur: Any, permissions: Any) -> dict[str, Any]:
    """Each external capability the seat may use without asking: None for always,
    or its rule — set_by as the setter's email, as a stop's ``by`` is (#92, #95)."""
    rules = {key: permissions.rules.get(key) for key in sorted(permissions.preauthorized)}
    setters = sorted({r.set_by for r in rules.values() if r is not None and r.set_by})
    emails: dict[str, str] = {}
    if setters:
        cur.execute("SELECT id::text AS id, email FROM users WHERE id::text = ANY(%s)",
                    (setters,))
        emails = {row["id"]: row["email"] for row in cur.fetchall()}
    return {key: None if rule is None else {
        "when": rule.condition.expression, "description": rule.condition.description,
        "set_by": None if rule.set_by is None else emails.get(rule.set_by)}
        for key, rule in rules.items()}


def _seat_detail(principal: Principal, seat_id: str) -> dict[str, Any]:
    """``get_agent_seat``'s body, for other capabilities of this package that need
    the same picture under the same reach rule. Call inside a transaction."""
    require_human(principal)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "read this agent seat")
        cur.execute(_SEATS.replace("{keys}", "") + "AND p.id = %s", (row["id"],))  # nosec B608
        detail = _seat(cur.fetchone())
        detail["budgets"] = _budget_rows(cur, row["id"])
        detail["subscriptions"] = _subscription_rows(cur, row["id"])
        permissions = resolve_subject(connection(), str(row["id"]))
        detail["stop"] = control.described(control.stopped(str(row["id"])))
        detail["compute_at_cap"] = permissions.compute_at_cap
        detail["compute_at_cap_effective"] = compute.at_cap(permissions)
        detail["preauthorized"] = _preauthorized(cur, permissions)
        detail["asking"] = _asking(detail["delegated"])
        subscribed = {s["event_key"] for s in detail["subscriptions"]}
        detail["subscribable"] = _subscribable(cur, permissions, subscribed)
        detail["event_descriptions"] = _event_descriptions(
            cur, sorted(subscribed | set(detail["subscribable"])))
    detail["piles"] = described_piles()
    effective = permissions.capabilities
    available = parent_permissions(row["reports_to"]).capabilities
    detail["effective"] = sorted(effective)
    detail["delegable"] = sorted(available - set(detail["delegated"]))
    return detail
