"""What an agent seat reads about itself, shown to the person who manages it.

DERIVED FROM CRADLE-DECISIONS.md #87 (the pilot's request, approved by the
developer 2026-10-18). The two sections every turn of the seat carries — what
it may do and what it is waiting on — exactly as the agent reads them, so a
manager can see why it acts as it does. Nothing here is new information: the
seat detail already shows the delegations, limits and budgets, and the inbox the
items; this is the same facts in the agent's words.
"""

from __future__ import annotations

from agent.authz import Principal, requires
from agent.seats.briefing import briefing
from agent.services.agent_seats._manage import seat_agent
from agent.services.authz_admin._shared import require_human
from agent.transactions import connection, transactional


@requires("org_agent:read_briefing", risk="read", entity="seat_id")
@transactional
def agent_seat_briefing(principal: Principal, seat_id: str) -> dict[str, str]:
    """What an agent seat you manage is told on every turn: what it may do, and
    what it is waiting on — the text its prompt carries, word for word."""
    from agent.toolkits.adapter import offered

    require_human(principal)
    with connection().cursor() as cur:
        agent = seat_agent(cur, principal, seat_id, "read this agent seat")
    return briefing(agent, offered(agent))
