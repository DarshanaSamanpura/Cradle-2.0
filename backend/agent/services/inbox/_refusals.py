"""Turning a refused agent call into an item — called by the tool adapter only.

DERIVED FROM docs/reference/INBOX.md §4.

Not a capability, deliberately: an agent must not be able to label its own item
``beyond_limits`` or ``confirmation`` — those kinds say *the gate* stopped the
call, and a person reads them that way. Only the adapter, holding the gate's own
exception, reaches this. The refusal itself is already in the audit log as a
failed call; the item records it again as its opening message.
"""

from __future__ import annotations

import uuid

from agent.authz import Principal
from agent.authz.limits import BeyondLimits, SentToOwner
from agent.services.inbox._items import NewItem, Proposal, as_json, dedupe_key, open_item
from agent.services.inbox._seats import parent_of_agent_seat
from agent.transactions import connection, transactional


@transactional
def raise_refusal(agent: Principal, refusal: SentToOwner) -> tuple[uuid.UUID, bool]:
    """The item for ``refusal`` in the agent's owner's inbox — the open one for the
    same call if it exists. Returns its id and whether it is new."""
    seat = str(agent.seat_id)
    arguments, _ = as_json(refusal.proposed)
    with connection().cursor() as cur:
        parent, deadline_hours = parent_of_agent_seat(cur, seat)
        reason = (refusal.condition.description if isinstance(refusal, BeyondLimits)
                  else str(refusal))
        return open_item(
            cur,
            NewItem(kind=refusal.kind, addressed_to=parent, title=str(refusal),
                    tenant_id=agent.tenant_id, deadline_hours=deadline_hours,
                    raised_by_seat=uuid.UUID(seat), raised_by=agent.id,
                    case_ref=refusal.case_ref,
                    correlation_id=refusal.correlation_id,
                    dedupe_key=refusal.dedupe or dedupe_key(seat, refusal.capability, arguments)),
            Proposal(refusal.capability, refusal.proposed, agent.id) if refusal.proposes else None,
            f"Stopped by the gate: {reason}",
        )
