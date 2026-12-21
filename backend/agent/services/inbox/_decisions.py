"""Closing, escalating and executing an item — shared by deciding with a button
(``decide.py``) and approving by message (``messages.py``), so both run an
approval through exactly the same code. Private to the inbox services.

**An outside call runs with nothing held** (CRADLE-DECISIONS.md #76). A proposal
whose capability is ``outside`` — every ``external`` one: an email, a model —
is not run inside the decision's transaction. The decision marks the item
running and commits; the call runs with no connection or lock; a second short
transaction records what happened. Any other proposal runs inside the decision,
in a savepoint, so the decision and the work commit together.
"""

from __future__ import annotations

import uuid
from typing import Any

from psycopg.types.json import Jsonb

from agent.authz import NotPermitted, Principal, declarations, journal
from agent.seats import claims
from agent.services.errors import Conflict, Refused
from agent.services.inbox import _corrections
from agent.services.inbox._execute import Outcome, run_as_person
from agent.services.inbox._items import add_message, as_json
from agent.services.inbox._seats import parent_of
from agent.transactions import connection, unit_of_work


def close_item(cur: Any, principal: Principal, item: Any, state: str, note: str | None) -> None:
    cur.execute("UPDATE inbox_items SET state = %s, resolved_at = now(), resolved_by = %s, "
                "resolution_note = %s WHERE id = %s",
                (state, uuid.UUID(principal.id), note, item["id"]))
    claims.item_decided(cur, item["id"])  # a case waiting on this answer is open again
    add_message(cur, item["id"], "system", None,
                f"{state.replace('_', ' ').capitalize()}" + (f": {note}" if note else ""))


def escalate_item(cur: Any, item: Any, why: str) -> dict[str, Any]:
    above = parent_of(cur, item["addressed_to"])
    if above is None:
        add_message(cur, item["id"], "system", None, f"{why} — and there is no seat above")
        return {"id": str(item["id"]), "state": "open", "escalated": False}
    cur.execute("UPDATE inbox_items SET addressed_to = %s WHERE id = %s", (above, item["id"]))
    add_message(cur, item["id"], "system", None, f"{why} — moved to the seat above")
    return {"id": str(item["id"]), "state": "open", "escalated": True}


def require_not_running(item: Any) -> None:
    """Refuse to approve an item whose approved run has not reported back."""
    if item["running_since"] is not None:
        raise Conflict("an approved run of this item has not reported back yet — if it "
                       "never does, it may or may not have happened: check, then take the "
                       "item over or reject it")


def runs_outside(proposal: Any) -> bool:
    """Whether the proposal's capability works outside the system, and so runs
    after the decision commits rather than inside it."""
    spec = declarations().get(proposal["capability"])
    return spec is not None and spec.outside


def execute_proposal(cur: Any, principal: Principal, item: Any, proposal: Any,
                     approved_by_message: int | None, *, teach: bool = True) -> dict[str, Any]:
    """Run a proposal inside the decision's transaction. Never an outside one."""
    _require_executable(proposal)
    with journal.approval(str(item["id"]), approved_by_message):
        outcome = run_as_person(principal, proposal["capability"], proposal["arguments"])
    return record_outcome(cur, principal, item, proposal, (outcome, approved_by_message),
                          teach=teach)


def start_outside_run(cur: Any, item: Any, proposal: Any) -> None:
    """Mark the item running, in the decision's transaction, before it commits."""
    _require_executable(proposal)
    cur.execute("UPDATE inbox_items SET running_since = now() WHERE id = %s", (item["id"],))


def finish_outside_run(principal: Principal, item: Any, proposal: Any,
                       approved_by_message: int | None, *, teach: bool = True,
                       ) -> dict[str, Any]:
    """Run an outside proposal the decision has committed, with nothing held, and
    record what happened in a short transaction of its own."""
    try:
        with journal.approval(str(item["id"]), approved_by_message):
            outcome = run_as_person(principal, proposal["capability"], proposal["arguments"])
    except Exception as err:
        _record_after(principal, item, proposal, (Outcome(ok=False, error=err),
                                                  approved_by_message), teach)
        raise
    return _record_after(principal, item, proposal, (outcome, approved_by_message), teach)


def _record_after(principal: Principal, item: Any, proposal: Any,
                  ran: tuple[Outcome, int | None], teach: bool) -> dict[str, Any]:
    with unit_of_work(), connection().cursor() as cur:
        cur.execute("UPDATE inbox_items SET running_since = NULL WHERE id = %s RETURNING *",
                    (item["id"],))
        return record_outcome(cur, principal, cur.fetchone(), proposal, ran, teach=teach)


def record_outcome(cur: Any, principal: Principal, item: Any, proposal: Any,
                   ran: tuple[Outcome, int | None], *, teach: bool = True) -> dict[str, Any]:
    """Record a run, then close, escalate or keep the item open with its failure.
    An approval that ran keeps what the person corrected (CRADLE-DECISIONS.md #96)."""
    outcome, approved_by_message = ran
    result, _ = as_json(outcome.result)
    cur.execute(
        "INSERT INTO inbox_executions (item_id, version, executed_by, acting_seat, "
        "approved_by_message, outcome, failure, result) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (item["id"], proposal["version"], uuid.UUID(principal.id),
         None if principal.seat_id is None else uuid.UUID(principal.seat_id),
         approved_by_message, "succeeded" if outcome.ok else "failed", outcome.failure,
         Jsonb(result)),
    )
    if item["state"] != "open":  # closed by someone else while an outside run was going
        add_message(cur, item["id"], "system", None,
                    f"The approved run of version {proposal['version']} "
                    + ("succeeded" if outcome.ok else f"failed: {outcome.failure}"))
        return {"id": str(item["id"]), "state": item["state"], "failure": outcome.failure}
    if isinstance(outcome.error, NotPermitted):
        return escalate_item(cur, item, "Approved, but you cannot do this yourself")
    if not outcome.ok:
        add_message(cur, item["id"], "system", None,
                    f"Approved version {proposal['version']}, but it failed: {outcome.failure}")
        return {"id": str(item["id"]), "state": "open", "failure": outcome.failure}
    close_item(cur, principal, item, "approved", f"version {proposal['version']}")
    _corrections.record(cur, principal, item, proposal["version"], teach)
    return {"id": str(item["id"]), "state": "approved", "version": proposal["version"],
            "result": result}


def _require_executable(proposal: Any) -> None:
    if not proposal["executable"]:
        raise Refused("this proposal cannot be run from the inbox — take it over instead")
