"""Delegating capabilities to an agent seat, and taking them back.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("From the owner's own
quota") and CRADLE-DECISIONS.md #13, #20.

Delegation is sharing, never transfer, and never a grant: the agent seat holds
``effective(seat above) ∩ delegated``, resolved on every call. A capability the
seat above does not hold is refused here rather than stored, because it could
never take effect and a dead entry would only mislead whoever reads the seat.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.seats import buddies, screen_assistant
from agent.services.agent_seats._manage import managed_agent_seat, parent_permissions
from agent.services.authz_admin._shared import require_human
from agent.services.errors import NotFound, Refused
from agent.transactions import connection, transactional


def _live_function(cur: Any, key: str) -> uuid.UUID:
    cur.execute("SELECT id FROM system_functions WHERE key = %s AND retired_at IS NULL",
                (key,))
    row = cur.fetchone()
    if row is None:
        raise NotFound("capability", key)
    return uuid.UUID(str(row["id"]))


@requires("org_agent:delegate", risk="write", entity="seat_id", audit_fields=("capability",))
@transactional
def delegate(principal: Principal, seat_id: str, capability: str) -> dict[str, str]:
    """Share a capability with an agent seat you manage — only one the seat above
    it holds. The agent can use it, and the tools behind it, from its next call."""
    require_human(principal)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "delegate to this agent seat")
        function = _live_function(cur, capability)
        # Its reads come from the declared forms, never a delegation (#104).
        screen_assistant.refuse(cur, row["id"], f"delegate {capability}")
        buddies.refuse(cur, row["id"], f"delegate {capability} — it has what its person has")
        if not parent_permissions(row["reports_to"]).allows(capability):
            raise Refused(f"cannot delegate {capability}: the seat above does not hold it")
        cur.execute(
            "INSERT INTO delegations (seat_id, function_id, granted_by) VALUES (%s, %s, %s) "
            "ON CONFLICT DO NOTHING",
            (row["id"], function, uuid.UUID(principal.id)),
        )
    return {"seat_id": seat_id, "capability": capability}


@requires("org_agent:revoke", risk="write", entity="seat_id", audit_fields=("capability",))
@transactional
def revoke_delegation(principal: Principal, seat_id: str, capability: str) -> dict[str, str]:
    """Take a delegated capability back from an agent seat you manage. Recorded
    as revoked, not deleted, so what the agent could do and when stays known."""
    require_human(principal)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "revoke from this agent seat")
        cur.execute(
            "UPDATE delegations d SET revoked_at = now(), revoked_by = %s "
            "FROM system_functions f WHERE f.id = d.function_id AND d.seat_id = %s "
            "AND f.key = %s AND d.revoked_at IS NULL RETURNING d.id",
            (uuid.UUID(principal.id), row["id"], capability),
        )
        if cur.fetchone() is None:
            raise NotFound("delegation", capability)
    return {"seat_id": seat_id, "capability": capability}
