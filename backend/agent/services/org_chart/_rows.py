"""Creating the rows of a seat — private to the chart and agent-seat services.

The capability checks and placement rules live in the callers
(``create_position``, ``create_agent_seat``, ``import_template``); these only
write the rows, so every path creates a seat exactly the same way.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import psycopg

from agent.authz import Principal
from agent.services.authz_admin._shared import tenant_of
from agent.services.errors import Conflict


def open_position(cur: Any, principal: Principal, title: str, parent: uuid.UUID | None,
                  *, description: str | None = None, template_ref: str | None = None,
                  ) -> uuid.UUID:
    """The two rows of a human seat — its principal and its position. Callers have
    already checked placement; a second root is a ``Conflict``."""
    pid = uuid.uuid4()
    cur.execute("INSERT INTO principals (id, kind, tenant_id) VALUES (%s, 'position', %s)",
                (pid, tenant_of(principal)))
    try:
        cur.execute(
            "INSERT INTO positions (id, title, reports_to, tenant_id, created_by, description, "
            "template_ref) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (pid, title, parent, tenant_of(principal), uuid.UUID(principal.id), description,
             template_ref),
        )
    except psycopg.errors.UniqueViolation:
        raise Conflict("the chart already has a root position") from None
    if parent is not None:
        _inherit_restrictions(cur, pid, parent)
    return pid


def _inherit_restrictions(cur: Any, pid: uuid.UUID, parent: uuid.UUID) -> None:
    """A new human seat starts with a copy of the restrictions its parent seat
    holds in its own name (``CRADLE-DECISIONS.md`` #82) — never the parent's groups'
    restrictions, which come with the groups. A copy, not a link: a later change to
    the parent, or a move, leaves the seat's rows as they are."""
    cur.execute(
        "INSERT INTO data_restrictions (id, scope, target_id, resource, denied_columns, "
        "row_predicate, tenant_id) SELECT gen_random_uuid(), 'principal', %s, resource, "
        "denied_columns, row_predicate, tenant_id FROM data_restrictions "
        "WHERE scope = 'principal' AND target_id = %s",
        (pid, parent),
    )


def open_agent_seat(cur: Any, principal: Principal, parent: uuid.UUID, title: str,
                    *, description: str | None = None, template_ref: str | None = None,
                    layer: str = "business") -> dict[str, str | None]:
    """The three rows of an agent seat — the position, the agent principal owned by
    it, and the holding between them. Callers have already checked placement."""
    return agent_seat_rows(cur, AgentSeatRows(
        tenant_of(principal), uuid.UUID(principal.id), parent, title, description=description,
        template_ref=template_ref, layer=layer))


@dataclass(frozen=True)
class AgentSeatRows:
    """What an agent seat's rows say: whose chart, who opened it, where and what."""

    tenant: uuid.UUID | str | None
    creator: uuid.UUID
    parent: uuid.UUID
    title: str
    description: str | None = None
    template_ref: str | None = None
    layer: str = "business"
    kind: str | None = None
    #: The person a buddy belongs to (``agent/seats/buddies.py``).
    buddy_for: uuid.UUID | None = None


def agent_seat_rows(cur: Any, rows: AgentSeatRows) -> dict[str, str | None]:
    """Write an agent seat — for ``open_agent_seat``, and for the seats Cradle opens
    with no caller: the Screen Assistant and buddies (``agent/seats/``)."""
    seat, agent = uuid.uuid4(), uuid.uuid4()
    cur.execute("INSERT INTO principals (id, kind, tenant_id) VALUES (%s, 'position', %s)",
                (seat, rows.tenant))
    cur.execute(
        "INSERT INTO positions (id, title, reports_to, tenant_id, created_by, seat_type, "
        "fabric_name, description, template_ref, layer, seat_kind, buddy_for) "
        "VALUES (%s, %s, %s, %s, %s, 'agent', %s, %s, %s, %s, %s, %s)",
        (seat, rows.title, rows.parent, rows.tenant, rows.creator, f"seat_{seat}",
         rows.description, rows.template_ref, rows.layer, rows.kind, rows.buddy_for),
    )
    cur.execute("INSERT INTO principals (id, kind, owner_id, tenant_id) "
                "VALUES (%s, 'agent', %s, %s)", (agent, seat, rows.tenant))
    cur.execute("INSERT INTO position_holders (position_id, holder_id, appointed_by) "
                "VALUES (%s, %s, %s)", (seat, agent, rows.creator))
    return {"id": str(seat), "title": rows.title, "reports_to": str(rows.parent),
            "agent_id": str(agent), "fabric_name": f"seat_{seat}", "layer": rows.layer,
            "description": rows.description}
