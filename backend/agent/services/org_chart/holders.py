"""Who holds a seat — appointing a person to a position, and ending a holding.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §2 ("The org chart is modelled
one to one") and §3 ("Two ways a seat gets authority").

Appointing someone hands them the position's groups, so it passes the same
escalation rule as adding a member to a group: every group bound to the
position, as the position's own restrictions narrow it, must be within the
appointer's reach (``CRADLE-DECISIONS.md`` #81). Holdings are dated, never
deleted, so the record always says who held a seat when.

People only, for now: agents hold seats through delegation, not groups, and
arrive with agent seats.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.seats import buddies
from agent.services.authz_admin._shared import (
    member_grant,
    parse_id,
    require_human,
    require_within_reach,
    tenant_of,
)
from agent.services.errors import Conflict, NotFound, Refused
from agent.services.inbox._vacancies import announce_if_vacant, close_if_filled
from agent.services.org_chart._chart import human_seat, require_beneath_seat
from agent.transactions import connection, transactional


def _human_in_tenant(cur: Any, principal: Principal, holder_id: str) -> uuid.UUID:
    hid = parse_id("principal", holder_id)
    cur.execute("SELECT kind FROM principals WHERE id = %s "
                "AND tenant_id IS NOT DISTINCT FROM %s", (hid, tenant_of(principal)))
    row = cur.fetchone()
    if row is None:
        raise NotFound("principal", holder_id)
    if row["kind"] != "human":
        raise Refused("only a person can be appointed to a position here")
    return hid


def _require_seat_within_reach(cur: Any, principal: Principal, pid: uuid.UUID) -> None:
    cur.execute("SELECT group_id FROM principal_groups WHERE principal_id = %s", (pid,))
    for row in cur.fetchall():
        require_within_reach(principal, member_grant(cur, row["group_id"], pid),
                             "appoint to this position")


@requires("org_holder:appoint", risk="write", entity="position_id",
          audit_fields=("holder_id",))
@transactional
def appoint_holder(principal: Principal, position_id: str, holder_id: str) -> dict[str, Any]:
    """Appoint a person of your tenant to a position beneath your seat. They act
    with the position's authority from their next request."""
    require_human(principal)
    with connection().cursor() as cur:
        pid = human_seat(cur, principal, position_id, "appoint a person to it")
        require_beneath_seat(cur, principal, pid, "appoint to this position")
        hid = _human_in_tenant(cur, principal, holder_id)
        _require_seat_within_reach(cur, principal, pid)
        cur.execute(
            "INSERT INTO position_holders (position_id, holder_id, appointed_by) "
            "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING RETURNING id",
            (pid, hid, uuid.UUID(principal.id)),
        )
        if cur.fetchone() is None:
            raise Conflict("that person already holds this position")
        close_if_filled(cur, pid, principal.id)
        buddies.reconcile(cur, tenant_of(principal))  # placed on the chart: their buddy
    return {"position_id": position_id, "holder_id": holder_id}


@requires("org_holder:end", risk="write", entity="position_id", audit_fields=("holder_id",))
@transactional
def end_holding(principal: Principal, position_id: str, holder_id: str) -> dict[str, Any]:
    """End a person's holding of a position beneath your seat. The position and
    everything beneath it stay; the seat is simply vacant until filled — and if
    agents report to it, the seat above is told, once."""
    require_human(principal)
    with connection().cursor() as cur:
        pid = human_seat(cur, principal, position_id, "end a holding of it here")
        require_beneath_seat(cur, principal, pid, "end a holding of this position")
        hid = parse_id("principal", holder_id)
        cur.execute("UPDATE position_holders SET until = now() "
                    "WHERE position_id = %s AND holder_id = %s AND until IS NULL RETURNING id",
                    (pid, hid))
        if cur.fetchone() is None:
            raise NotFound("holding", holder_id)
        announce_if_vacant(cur, pid, principal.tenant_id)
        buddies.reconcile(cur, tenant_of(principal))  # off the chart: buddy retired
    return {"position_id": position_id, "holder_id": holder_id}
