"""Deciding an item — approve, correct, reject or take over.

DERIVED FROM docs/reference/INBOX.md §5 and CRADLE-DECISIONS.md #23, #31, #76.

**An approval runs as the person.** The proposal's capability is called with the
deciding person's own principal, through ``@requires``, so their own permissions
decide — never the agent's. If they could not make the call themselves, the
item moves up the chart. An approval names the version it approves, and only
the current version can be approved: a proposal revised after the person looked
is never what runs. The item is locked for the decision, and only an open item
not already running can be approved, so an item executes at most once.

**Nothing is held while an outside call runs.** Deciding is ``outside``: it opens
its own short transactions. An approved email or model call runs after the
decision commits, between two of them (``_decisions.py``).
"""

from __future__ import annotations

from typing import Any, Literal

from agent.authz import Principal, requires
from agent.services.errors import Conflict, Invalid, NotFound, Refused
from agent.services.inbox._decisions import (
    close_item,
    execute_proposal,
    finish_outside_run,
    require_not_running,
    runs_outside,
    start_outside_run,
)
from agent.services.inbox._items import Proposal, add_proposal, current_proposal, item_for_me
from agent.transactions import connection, unit_of_work

Decision = Literal["approve", "correct", "reject", "take_over"]
_CLOSED = {"reject": "rejected", "take_over": "taken_over"}


@requires("inbox:decide", risk="write", entity="item_id", audit_fields=("state", "version"),
          outside=True)
def decide_item(principal: Principal, item_id: str, decision: Decision,
                version: int | None = None, arguments: dict[str, Any] | None = None,
                note: str | None = None, teach: bool = True) -> dict[str, Any]:
    """Decide an item addressed to your seat. Approve or correct name the proposal
    version you saw; correcting writes a new version with your ``arguments`` and
    approves that. Approved proposals run as you, with your own permissions. What
    you corrected is kept, and taught to the agent unless ``teach`` is false."""
    if principal.kind != "human":
        raise Refused("only a person decides an item")
    with unit_of_work(), connection().cursor() as cur:
        item = item_for_me(cur, principal, item_id, lock=True)
        if item["state"] != "open":
            raise Conflict(f"this item is already {item['state']}")
        if decision in _CLOSED:
            close_item(cur, principal, item, _CLOSED[decision], note)
            return {"id": item_id, "state": _CLOSED[decision]}
        require_not_running(item)
        proposal = _approved(cur, principal, item, decision, (version, arguments, note))
        if not runs_outside(proposal):
            return execute_proposal(cur, principal, item, proposal, approved_by_message=None,
                                    teach=teach)
        start_outside_run(cur, item, proposal)
    return finish_outside_run(principal, item, proposal, approved_by_message=None, teach=teach)


def _approved(cur: Any, principal: Principal, item: Any, decision: str,
              seen: tuple[int | None, dict[str, Any] | None, str | None]) -> Any:
    """The proposal version to run — the one seen, or the person's correction of it."""
    version, arguments, note = seen
    proposal = current_proposal(cur, item["id"])
    if proposal is None:
        raise Refused("there is nothing to approve — answer it, or take it over")
    if version != proposal["version"]:
        raise Conflict(f"the proposal is now version {proposal['version']} — "
                       "review it before deciding")
    if decision == "correct":
        if arguments is None:
            raise Invalid("a correction needs the corrected arguments")
        add_proposal(cur, item["id"], Proposal(proposal["capability"], arguments,
                                               principal.id, note))
        return current_proposal(cur, item["id"])
    if decision != "approve":
        raise NotFound("decision", str(decision))
    return proposal
