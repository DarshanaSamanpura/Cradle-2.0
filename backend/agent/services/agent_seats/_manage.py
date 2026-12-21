"""Who manages an agent seat, and what it may be given. Private to this package.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §3–§4 and CRADLE-DECISIONS.md #19, #20.

**Managing.** A caller acting in a seat manages the agent seats strictly beneath
it — those of their own seat and of everyone below them. A caller holding no
seat manages only the agent seats under their *implicit seat*: in a deployment
without a chart that is their own Buddies, and nobody else's. Unlike chart
administration, holding no seat is never a licence over the whole tenant here.

**The implicit seat** is created the first time a person holding no seat
creates an agent. It carries their own groups, is never held or shown on the
chart, and owns their agent seats.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal
from agent.authz.decisions import resolve_subject
from agent.authz.permissions import Permissions
from agent.services.authz_admin._shared import parse_id, tenant_of
from agent.services.errors import Conflict, NotFound, Refused
from agent.services.org_chart._chart import is_beneath
from agent.transactions import connection


def implicit_seat(cur: Any, principal: Principal, *, create: bool) -> uuid.UUID | None:
    """The caller's implicit seat — created on first need when ``create``."""
    me = uuid.UUID(principal.id)
    cur.execute("SELECT id FROM positions WHERE implicit_for = %s AND retired_at IS NULL", (me,))
    row = cur.fetchone()
    if row is not None:
        return uuid.UUID(str(row["id"]))
    if not create:
        return None
    sid = uuid.uuid4()
    cur.execute("INSERT INTO principals (id, kind, tenant_id) VALUES (%s, 'position', %s)",
                (sid, tenant_of(principal)))
    cur.execute(
        "INSERT INTO positions (id, title, tenant_id, created_by, implicit_for) "
        "VALUES (%s, 'Personal seat', %s, %s, %s)",
        (sid, tenant_of(principal), me, me),
    )
    return sid


def agent_seat(cur: Any, principal: Principal, seat_id: str) -> Any:
    """A live agent seat of the caller's tenant: ``id``, ``title``, ``reports_to``."""
    sid = parse_id("agent seat", seat_id)
    cur.execute("SELECT id, title, reports_to FROM positions WHERE id = %s "
                "AND seat_type = 'agent' AND retired_at IS NULL "
                "AND tenant_id IS NOT DISTINCT FROM %s", (sid, tenant_of(principal)))
    row = cur.fetchone()
    if row is None:
        raise NotFound("agent seat", seat_id)
    return row


def manages(cur: Any, principal: Principal, seat: uuid.UUID) -> bool:
    if principal.seat_id is not None:
        return is_beneath(cur, seat, uuid.UUID(principal.seat_id))
    own = implicit_seat(cur, principal, create=False)
    return own is not None and is_beneath(cur, seat, own)


def managed_agent_seat(cur: Any, principal: Principal, seat_id: str, action: str) -> Any:
    """An agent seat the caller manages. Another's reads as a refusal, not as
    not-found: the seat is on the chart the caller can already see."""
    row = agent_seat(cur, principal, seat_id)
    if not manages(cur, principal, uuid.UUID(str(row["id"]))):
        raise Refused(f"cannot {action}: you do not manage that agent seat")
    return row


def seat_agent(cur: Any, principal: Principal, seat_id: str, action: str) -> Principal:
    """The agent of a seat the caller manages, acting in it with the seat's
    permissions resolved now — the principal its own calls run as."""
    row = managed_agent_seat(cur, principal, seat_id, action)
    cur.execute("SELECT holder_id FROM position_holders WHERE position_id = %s "
                "AND until IS NULL LIMIT 1", (row["id"],))
    holder = cur.fetchone()
    if holder is None:
        raise Conflict("this agent seat has no agent")
    seat = str(row["id"])
    return Principal(id=str(holder["holder_id"]), kind="agent", seat_id=seat,
                     tenant_id=principal.tenant_id,
                     permissions=resolve_subject(connection(), seat))


def placement(cur: Any, principal: Principal, reports_to: str | None) -> uuid.UUID:
    """Where a new or moved agent seat goes: beneath a human seat the caller acts
    in or manages, or — for a caller holding no seat — their implicit seat."""
    if principal.seat_id is None:
        if reports_to is not None:
            raise Refused("you hold no seat, so your agents report to you alone")
        own = implicit_seat(cur, principal, create=True)
        assert own is not None  # nosec B101 — create=True always returns a seat
        return own
    seat = uuid.UUID(principal.seat_id)
    parent = seat if reports_to is None else parse_id("position", reports_to)
    cur.execute("SELECT seat_type FROM positions WHERE id = %s AND retired_at IS NULL "
                "AND implicit_for IS NULL AND tenant_id IS NOT DISTINCT FROM %s",
                (parent, tenant_of(principal)))
    row = cur.fetchone()
    if row is None:
        raise NotFound("position", str(parent))
    if row["seat_type"] != "human":
        raise Refused("an agent seat reports to a human seat, never to another agent")
    if parent != seat and not is_beneath(cur, parent, seat):
        raise Refused("that position is outside your part of the chart")
    return parent


def parent_permissions(parent: uuid.UUID) -> Permissions:
    """What the seat above holds now — the most an agent beneath it can be given."""
    return resolve_subject(connection(), str(parent))

