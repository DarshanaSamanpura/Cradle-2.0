"""Creating, moving and retiring agent seats.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §3 ("Creating an agent is
opening a vacancy", "Reassignment re-checks authority", "Retiring a seat").

Creating an agent seat makes three rows: the position (the job — delegations,
memory pointer, record), the agent principal that holds it (what runs), and the
holding between them. The agent principal's owner is its seat, so it can never
act on anything but the seat's authority. Only people create seats.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.seats import buddies, screen_assistant
from agent.services.agent_seats._manage import (
    managed_agent_seat,
    parent_permissions,
    placement,
)
from agent.services.authz_admin._shared import require_human
from agent.services.errors import Invalid, Refused
from agent.services.org_chart._chart import lock_chart
from agent.services.org_chart._rows import open_agent_seat
from agent.transactions import connection, transactional


def _titled(title: str) -> str:
    cleaned = title.strip()
    if not cleaned:
        raise Refused("an agent seat needs a title")
    return cleaned


@requires("org_agent:create", risk="write", entity_from_result="id",
          audit_fields=("title", "reports_to", "agent_id"))
@transactional
def create_agent_seat(principal: Principal, title: str, reports_to: str | None = None,
                      layer: str = "business", description: str | None = None,
                      ) -> dict[str, Any]:
    """Open an agent seat beneath your own — or beneath a human seat you manage —
    held by a new agent. It starts with nothing delegated. ``layer`` says whether it
    is a business agent or a system agent (CRADLE-DECISIONS.md #61) — a label.
    ``description`` is its job, the standing instruction its model works from."""
    require_human(principal)
    with connection().cursor() as cur:
        lock_chart(cur, principal)
        parent = placement(cur, principal, reports_to)
        return open_agent_seat(cur, principal, parent, _titled(title), layer=_layer(layer),
                               description=_described(description))


LAYERS = ("business", "system")
DESCRIPTION_MAX = 4000


def _described(description: str | None) -> str | None:
    """The job as stored: trimmed, at most ``DESCRIPTION_MAX`` characters; None
    when empty — the seat's prompt then asks its owner what its job is."""
    if description is None or not description.strip():
        return None
    cleaned = description.strip()
    if len(cleaned) > DESCRIPTION_MAX:
        raise Invalid(f"an agent seat's description is at most {DESCRIPTION_MAX} characters")
    return cleaned


def _layer(layer: str) -> str:
    if layer not in LAYERS:
        raise Invalid(f"an agent seat's layer is one of {', '.join(LAYERS)}")
    return layer


@requires("org_agent:set_layer", risk="write", entity="seat_id", audit_fields=("layer",))
@transactional
def set_agent_layer(principal: Principal, seat_id: str, layer: str) -> dict[str, Any]:
    """Mark an agent seat you manage as a business agent or a system agent. A label
    for people and screens: it changes nothing the agent may do."""
    require_human(principal)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "change this agent seat")
        buddies.refuse(cur, row["id"], "change its layer")
        cur.execute("UPDATE positions SET layer = %s WHERE id = %s", (_layer(layer), row["id"]))
    return {"id": seat_id, "layer": layer}


@requires("org_agent:set_description", risk="write", entity="seat_id",
          audit_fields=("description",))
@transactional
def set_agent_description(principal: Principal, seat_id: str, description: str,
                          ) -> dict[str, Any]:
    """Set the job of an agent seat you manage — the standing instruction its model
    works from. It changes nothing the agent may do: every call still goes through
    its delegations, limits, budgets and the inbox. Empty clears it."""
    require_human(principal)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "change this agent seat")
        stored = _described(description)
        cur.execute("UPDATE positions SET description = %s WHERE id = %s", (stored, row["id"]))
    return {"id": seat_id, "description": stored}


def _move_plan(cur: Any, principal: Principal, seat_id: str, reports_to: str,
               ) -> tuple[uuid.UUID, uuid.UUID, list[str]]:
    """The seat, its new parent, and the delegations the new parent cannot cover."""
    row = managed_agent_seat(cur, principal, seat_id, "move this agent seat")
    buddies.refuse(cur, row["id"], "move it — it stays with its person")
    parent = placement(cur, principal, reports_to)
    covered = parent_permissions(parent).capabilities
    cur.execute(
        "SELECT f.key FROM delegations d JOIN system_functions f ON f.id = d.function_id "
        "WHERE d.seat_id = %s AND d.revoked_at IS NULL ORDER BY f.key", (row["id"],))
    lost = [r["key"] for r in cur.fetchall() if r["key"] not in covered]
    return uuid.UUID(str(row["id"])), parent, lost


@requires("org_agent:preview_move", risk="read", entity="seat_id")
@transactional
def preview_agent_seat_move(principal: Principal, seat_id: str, reports_to: str,
                            ) -> dict[str, Any]:
    """What moving an agent seat beneath ``reports_to`` would cost it: the
    delegated capabilities the new seat above does not hold. Changes nothing."""
    require_human(principal)
    with connection().cursor() as cur:
        _, _, lost = _move_plan(cur, principal, seat_id, reports_to)
    return {"id": seat_id, "reports_to": reports_to, "would_lose": lost}


@requires("org_agent:move", risk="write", entity="seat_id",
          audit_fields=("reports_to", "lost"))
@transactional
def move_agent_seat(principal: Principal, seat_id: str, reports_to: str) -> dict[str, Any]:
    """Move an agent seat beneath another human seat you manage. Delegations the
    new seat above cannot cover are revoked — not left as entries that silently
    no longer apply — and named in the result, as the preview showed."""
    require_human(principal)
    with connection().cursor() as cur:
        lock_chart(cur, principal)
        sid, parent, lost = _move_plan(cur, principal, seat_id, reports_to)
        cur.execute(
            "UPDATE delegations d SET revoked_at = now(), revoked_by = %s "
            "FROM system_functions f WHERE f.id = d.function_id AND d.seat_id = %s "
            "AND d.revoked_at IS NULL AND f.key = ANY(%s)",
            (uuid.UUID(principal.id), sid, lost),
        )
        cur.execute("UPDATE positions SET reports_to = %s WHERE id = %s", (parent, sid))
    return {"id": seat_id, "reports_to": str(parent), "lost": lost}


@requires("org_agent:retire", risk="write", entity="seat_id")
@transactional
def retire_agent_seat(principal: Principal, seat_id: str) -> None:
    """Retire an agent seat: it holds nothing and receives nothing from now on.
    Its delegations, holder and record stay, for whoever answers for it."""
    require_human(principal)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "retire this agent seat")
        screen_assistant.refuse(cur, row["id"], "retire it — Cradle keeps one per company")
        buddies.refuse(cur, row["id"], "retire it — an administrator switches it off instead")
        cur.execute("UPDATE position_holders SET until = now() "
                    "WHERE position_id = %s AND until IS NULL", (row["id"],))
        cur.execute("UPDATE positions SET retired_at = now() WHERE id = %s", (row["id"],))


@requires("org_agent:set_deadline", risk="write", entity="seat_id", audit_fields=("hours",))
@transactional
def set_item_deadline(principal: Principal, seat_id: str, hours: int) -> dict[str, Any]:
    """How long an item this agent seat raises waits for a decision before it moves
    up the chart. Applies to items raised from now on."""
    require_human(principal)
    if not 1 <= hours <= 24 * 90:
        raise Refused("an item deadline is between 1 hour and 90 days")
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "set this agent seat's deadline")
        cur.execute("UPDATE positions SET item_deadline_hours = %s WHERE id = %s",
                    (hours, row["id"]))
    return {"id": seat_id, "item_deadline_hours": hours}
