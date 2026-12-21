"""Shaping the chart — creating, renaming, moving and retiring positions.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §2–§3.

A position is a principal (``kind = 'position'``) so groups can bind to it
through ``principal_groups``, exactly as to a person; its title and reporting
line live in ``positions``. Positions are retired, never deleted: the record of
who held a seat and what was done in it outlives the seat.

One live human position per company is marked System Administrator
(CRADLE-DECISIONS.md #98). The mark moves, never disappears: the marked position
is not retired until the mark has moved to another.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.seats import buddies, screen_assistant
from agent.services.authz_admin._shared import require_human, tenant_of
from agent.services.errors import Refused
from agent.services.inbox._vacancies import hand_up_items
from agent.services.org_chart._chart import (
    human_seat,
    is_beneath,
    live_position,
    lock_chart,
    require_beneath_seat,
    require_within_seat,
)
from agent.services.org_chart._rows import open_position
from agent.transactions import connection, transactional


def _titled(title: str) -> str:
    cleaned = title.strip()
    if not cleaned:
        raise Refused("a position needs a title")
    return cleaned


def _parent(cur: Any, principal: Principal, reports_to: str | None) -> uuid.UUID | None:
    if reports_to is None:
        return None
    return human_seat(cur, principal, reports_to, "place a position beneath it")


@requires("org_position:create", risk="write", entity_from_result="id",
          audit_fields=("title", "reports_to", "restrictions"))
@transactional
def create_position(principal: Principal, title: str, reports_to: str | None = None,
                    ) -> dict[str, Any]:
    """Open a position on the chart, reporting to ``reports_to`` — your own seat or
    one beneath it. A position with no manager is the tenant's root; there is one.

    The new position starts with a copy of the row and column restrictions its
    manager's seat holds in its own name, so a seat opened inside one branch never
    sees more of the records than the seat above it."""
    require_human(principal)
    with connection().cursor() as cur:
        lock_chart(cur, principal)
        parent = _parent(cur, principal, reports_to)
        require_within_seat(cur, principal, parent, "create this position")
        pid = open_position(cur, principal, _titled(title), parent)
        cur.execute("SELECT count(*) AS n FROM data_restrictions "
                    "WHERE scope = 'principal' AND target_id = %s", (pid,))
        inherited = (cur.fetchone() or {"n": 0})["n"]
    return {"id": str(pid), "title": title.strip(), "reports_to": reports_to,
            "restrictions": inherited}


@requires("org_position:rename", risk="write", entity="position_id", audit_fields=("title",))
@transactional
def rename_position(principal: Principal, position_id: str, title: str) -> dict[str, Any]:
    """Change a position's title. Its authority and holders are untouched."""
    require_human(principal)
    with connection().cursor() as cur:
        pid = live_position(cur, principal, position_id)
        require_beneath_seat(cur, principal, pid, "rename this position")
        cur.execute("UPDATE positions SET title = %s WHERE id = %s", (_titled(title), pid))
    return {"id": position_id, "title": title.strip()}


@requires("org_position:move", risk="write", entity="position_id",
          audit_fields=("reports_to",))
@transactional
def move_position(principal: Principal, position_id: str, reports_to: str) -> dict[str, Any]:
    """Make a position report to another, within your part of the chart.

    The positions beneath it move with it. A human seat keeps its groups and its
    restrictions — a person's authority changes deliberately, never as a side
    effect of a move.
    """
    require_human(principal)
    with connection().cursor() as cur:
        lock_chart(cur, principal)
        pid = human_seat(cur, principal, position_id, "move it here — use the agent seat move")
        parent = human_seat(cur, principal, reports_to, "place a position beneath it")
        require_beneath_seat(cur, principal, pid, "move this position")
        require_within_seat(cur, principal, parent, "move this position there")
        if parent == pid or is_beneath(cur, parent, pid):
            raise Refused("cannot move a position beneath itself")
        cur.execute("UPDATE positions SET reports_to = %s WHERE id = %s", (parent, pid))
    return {"id": position_id, "reports_to": reports_to}


@requires("org_position:retire", risk="write", entity="position_id")
@transactional
def retire_position(principal: Principal, position_id: str) -> None:
    """Retire a position and end its holdings. Only one with nothing live beneath
    it: the positions below are moved or retired first, so none is orphaned."""
    require_human(principal)
    with connection().cursor() as cur:
        lock_chart(cur, principal)
        pid = live_position(cur, principal, position_id)
        require_beneath_seat(cur, principal, pid, "retire this position")
        cur.execute("SELECT system_administrator FROM positions WHERE id = %s", (pid,))
        if (cur.fetchone() or {}).get("system_administrator"):
            raise Refused("cannot retire the System Administrator's position: "
                          "mark another position System Administrator first")
        cur.execute("SELECT 1 FROM positions WHERE reports_to = %s AND retired_at IS NULL",
                    (pid,))
        if cur.fetchone() is not None:
            raise Refused("cannot retire a position with live positions beneath it")
        cur.execute("UPDATE position_holders SET until = now() "
                    "WHERE position_id = %s AND until IS NULL", (pid,))
        cur.execute("UPDATE positions SET retired_at = now() WHERE id = %s", (pid,))
        hand_up_items(cur, pid)
        buddies.reconcile(cur, tenant_of(principal))  # its holders may have left the chart



@requires("org_position:mark_system_administrator", risk="write", entity="position_id",
          audit_fields=("previous",))
@transactional
def mark_system_administrator(principal: Principal, position_id: str) -> dict[str, Any]:
    """Make a human position the company's System Administrator — the one who runs
    the system and supervises Cradle's system agents. The mark moves from the
    position that held it; both must be within your part of the chart."""
    require_human(principal)
    with connection().cursor() as cur:
        lock_chart(cur, principal)
        pid = human_seat(cur, principal, position_id, "make it the System Administrator")
        require_beneath_seat(cur, principal, pid, "mark this position")
        cur.execute("SELECT id FROM positions WHERE system_administrator "
                    "AND tenant_id IS NOT DISTINCT FROM %s", (tenant_of(principal),))
        row = cur.fetchone()
        previous = None if row is None else uuid.UUID(str(row["id"]))
        if previous is not None and previous != pid:
            require_beneath_seat(cur, principal, previous, "move the mark from it")
            cur.execute("UPDATE positions SET system_administrator = false WHERE id = %s",
                        (previous,))
        cur.execute("UPDATE positions SET system_administrator = true WHERE id = %s", (pid,))
        screen_assistant.open_beneath(cur, pid, tenant_of(principal))
    return {"id": position_id, "system_administrator": True,
            "previous": None if previous is None else str(previous)}
