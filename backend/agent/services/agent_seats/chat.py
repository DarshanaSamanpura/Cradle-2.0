"""Talking to an agent seat you manage."""

from __future__ import annotations

from typing import Any

from agent.authz import Principal, requires
from agent.services.agent_seats._manage import managed_agent_seat
from agent.services.authz_admin._shared import require_human
from agent.services.errors import Conflict
from agent.transactions import connection, transactional


@requires("org_agent:chat", risk="read", entity="seat_id")
@transactional
def chat_target(principal: Principal, seat_id: str) -> dict[str, Any]:
    """Chat with an agent seat you manage: who holds it, its memory and its job.
    Talking adds nothing to what the agent may do — its own delegations, limits
    and risk gate apply to every action it takes."""
    require_human(principal)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "chat with it")
        cur.execute(
            "SELECT p.fabric_name, p.description, "
            "  (SELECT h.holder_id FROM position_holders h WHERE h.position_id = p.id "
            "   AND h.until IS NULL LIMIT 1) AS agent_id "
            "FROM positions p WHERE p.id = %s",
            (row["id"],),
        )
        seat = cur.fetchone()
    if seat is None or seat["agent_id"] is None:
        raise Conflict("this agent seat is vacant — no agent holds it", code="seat_vacant")
    return {
        "seat_id": str(row["id"]),
        "title": row["title"],
        "agent_id": str(seat["agent_id"]),
        "fabric_name": seat["fabric_name"],
        "job": seat["description"] or "",
    }
