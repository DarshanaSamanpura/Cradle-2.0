"""An agent seat's memory instructions, set by whoever manages it.

DERIVED FROM CRADLE-DECISIONS.md #106. The four parts and how they are shown live
in ``agent/seats/memory.py``; here are the capability that changes them and the one
that asks the setup assistant for a draft — Suggest. A draft is only returned: the
person edits it and saves it with ``set_agent_memory``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from psycopg.types.json import Jsonb

from agent import setup_assistant
from agent.authz import Principal, requires
from agent.seats import memory
from agent.services.agent_seats._manage import managed_agent_seat
from agent.services.agent_seats._proposals import InvalidProposal
from agent.services.agent_seats.setup import NOT_INSTALLED, _check, _read_context
from agent.services.authz_admin._shared import require_human
from agent.services.errors import Conflict, Invalid
from agent.setup_assistant import Turn
from agent.transactions import connection, transactional


def _stored(parts: Mapping[str, Any] | None) -> dict[str, str] | None:
    try:
        return memory.cleaned(parts)
    except ValueError as exc:
        raise Invalid(str(exc)) from exc


@requires("org_agent:set_memory", risk="write", entity="seat_id",
          audit_fields=("memory",))
@transactional
def set_agent_memory(principal: Principal, seat_id: str, parts: Mapping[str, Any],
                     ) -> dict[str, Any]:
    """Set the memory instructions of an agent seat you manage: what it remembers,
    what it never remembers, what it links what it keeps to, and when it looks
    first. They change nothing the agent may do. All parts empty clears them; the
    agent is then told none are agreed yet."""
    require_human(principal)
    stored = _stored(parts)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "change this agent seat")
        cur.execute("UPDATE positions SET memory = %s WHERE id = %s",
                    (None if stored is None else Jsonb(stored), row["id"]))
    return {"id": seat_id, "memory": stored}


#: What Suggest asks the setup assistant for.
DRAFT_ASK = ("Draft memory instructions for this agent seat from what you know of it, "
             "as one memory proposal.")


@requires("org_agent:draft_memory", risk="read", entity="seat_id", outside=True)
def draft_agent_memory(principal: Principal, seat_id: str) -> dict[str, Any]:
    """Ask the setup assistant to draft memory instructions for an agent seat you
    manage, from its job, what it may do, its subscriptions, what it is waiting on
    and the kinds of thing it can link memories to. Nothing is saved: the draft is
    returned for you to edit and save."""
    require_human(principal)
    if not setup_assistant.installed():
        raise Conflict("no setup assistant is installed here to draft them — write the "
                       "memory instructions by hand", code=NOT_INSTALLED)
    context = _read_context(principal, seat_id)
    reply = setup_assistant.ask(context, [Turn("person", DRAFT_ASK)])  # nothing held
    proposal = reply.proposal
    if proposal is None or proposal.get("kind") != "memory":
        return {"id": seat_id, "draft": None, "text": reply.text}
    try:
        draft = _check(proposal, context)
    except InvalidProposal as err:
        return {"id": seat_id, "draft": None, "text": f"I couldn't draft them: {err}."}
    return {"id": seat_id, "draft": {k: v for k, v in draft.items() if k != "kind"},
            "text": reply.text}
