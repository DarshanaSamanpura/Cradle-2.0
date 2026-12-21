"""What every change to the chart checks before it changes anything.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §3 ("Authority flows down and
only shrinks").

**Chart reach.** A caller acting in a seat changes only the part of the chart
strictly beneath that seat: a manager shapes their own team, never their own
box, their peers' or anything above. A caller holding no seat — the bootstrap
administrator of a deployment, before or outside the chart — may change the
whole of their tenant's chart; the capabilities they were granted are the
control. Private to this package.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal
from agent.services.authz_admin._shared import parse_id, tenant_of
from agent.services.errors import NotFound, Refused


def lock_chart(cur: Any, principal: Principal) -> None:
    """Serialize chart changes per tenant, so two concurrent moves cannot each
    pass the cycle check and together make a loop."""
    tenant = tenant_of(principal)
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f"cradle_chart:{'' if tenant is None else tenant}",))


def live_seat(cur: Any, principal: Principal, position_id: str) -> Any:
    """A live position of the caller's tenant, as a row with ``id``, ``seat_type``,
    ``reports_to`` and ``implicit_for``. Retired, foreign and implicit seats are
    not found: an implicit seat is not on the chart."""
    pid = parse_id("position", position_id)
    cur.execute("SELECT id, seat_type, reports_to, implicit_for FROM positions "
                "WHERE id = %s AND retired_at IS NULL AND implicit_for IS NULL "
                "AND tenant_id IS NOT DISTINCT FROM %s", (pid, tenant_of(principal)))
    row = cur.fetchone()
    if row is None:
        raise NotFound("position", position_id)
    return row


def live_position(cur: Any, principal: Principal, position_id: str) -> uuid.UUID:
    """A live position of the caller's tenant — its id. See ``live_seat``."""
    row = live_seat(cur, principal, position_id)
    return uuid.UUID(str(row["id"]))


def human_seat(cur: Any, principal: Principal, position_id: str, action: str) -> uuid.UUID:
    """A live human seat. Agent seats get authority by delegation, not groups or
    appointment, and have nothing beneath them this phase."""
    row = live_seat(cur, principal, position_id)
    if row["seat_type"] != "human":
        raise Refused(f"cannot {action}: that is an agent seat")
    return uuid.UUID(str(row["id"]))


def is_beneath(cur: Any, position: uuid.UUID, ancestor: uuid.UUID) -> bool:
    """``position`` sits somewhere below ``ancestor`` — strictly."""
    cur.execute(
        "WITH RECURSIVE up(id) AS ("
        "  SELECT reports_to FROM positions WHERE id = %s"
        "  UNION SELECT p.reports_to FROM positions p JOIN up ON p.id = up.id"
        ") SELECT 1 FROM up WHERE id = %s",
        (position, ancestor),
    )
    return cur.fetchone() is not None


def require_beneath_seat(cur: Any, principal: Principal, position: uuid.UUID,
                         action: str) -> None:
    """Refuse unless ``position`` is strictly beneath the caller's seat."""
    if principal.seat_id is None:
        return
    if not is_beneath(cur, position, uuid.UUID(principal.seat_id)):
        raise Refused(f"cannot {action}: the position is not beneath your seat")


def require_within_seat(cur: Any, principal: Principal, parent: uuid.UUID | None,
                        action: str) -> None:
    """Refuse unless ``parent`` is the caller's seat or beneath it — where a new
    or moved position may be placed. No parent at all means a root, which only
    a caller outside the chart may create."""
    if principal.seat_id is None:
        return
    seat = uuid.UUID(principal.seat_id)
    if parent is None or (parent != seat and not is_beneath(cur, parent, seat)):
        raise Refused(f"cannot {action}: it would be placed outside your part of the chart")
