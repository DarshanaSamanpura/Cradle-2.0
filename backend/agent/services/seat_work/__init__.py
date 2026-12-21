"""An agent's own work on a case — waiting on someone outside the system.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §7 and CRADLE-DECISIONS.md #69.

Every agent holds ``seat_work:wait`` (``AGENT_WORK`` in ``agent/authz/decisions.py``).
A wait is always on a case the agent is working on now — its seat holds a live
claim on it — and always has a time limit, so nothing waits forever. Waiting on a
person needs no call: Cradle records it itself when a run leaves an open item.
"""

from __future__ import annotations

from typing import Any

from agent.authz import Principal, requires
from agent.seats import claims
from agent.services.errors import Invalid, Refused
from agent.transactions import connection, transactional

MAX_WAIT_HOURS = 24 * 30


@requires("seat_work:wait", risk="write", audit_fields=("case_ref", "waiting_until"))
@transactional
def wait_for_outside(principal: Principal, case_ref: str, reason: str, hours: int,
                     ) -> dict[str, Any]:
    """Mark the case you are working on as waiting on someone outside the system — a
    supplier's reply, a customer calling back — for ``hours`` (1 to 720). Until then
    the sweep leaves it alone; a new event on the case still wakes you, and after
    the time it is swept again as usual."""
    if principal.kind != "agent" or principal.seat_id is None:
        raise Refused("only an agent working on a case in its seat can wait on it")
    if isinstance(hours, bool) or not isinstance(hours, int) or not 1 <= hours <= MAX_WAIT_HOURS:
        raise Invalid(f"a wait is between 1 and {MAX_WAIT_HOURS} hours")
    cleaned = reason.strip()
    if not cleaned or len(cleaned) > 500:
        raise Invalid("say in a sentence (at most 500 characters) who you are waiting on")
    with connection().cursor() as cur:
        until = claims.wait_outside(cur, principal.seat_id, case_ref, hours, cleaned)
    if until is None:
        raise Refused(f"you are not working on {case_ref} now — only a case you were woken "
                      "for can wait")
    return {"case_ref": case_ref, "waiting_until": until.isoformat(), "reason": cleaned}


__all__ = ["MAX_WAIT_HOURS", "wait_for_outside"]
