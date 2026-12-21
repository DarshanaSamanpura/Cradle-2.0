"""Talking with the setup assistant about an agent seat you manage.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Setting up by conversation")
and CRADLE-DECISIONS.md #36.

The conversation is stateless here: the client sends the turns so far, the
installed assistant (``agent/setup_assistant.py``) answers, and its proposal —
if any — is checked against what the seat could be given before it leaves. A
proposal that fails becomes a plain sentence saying why. Nothing is stored and
nothing changes: the person applies a proposal through the seat's own endpoints.

**No transaction spans the model call** (CRADLE-DECISIONS.md #47). The seat is read in
one short transaction, the assistant answers with nothing held — no pool slot,
lock or snapshot — and the proposal is checked in a second short one, against
the event catalogue as it is then.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from agent import setup_assistant
from agent.authz import Principal, declarations, requires
from agent.seats.gaps import described as gap_topics
from agent.seats.open_loops import describe_open_loops
from agent.seed.anchors import ANCHORS
from agent.services.agent_seats._proposals import InvalidProposal, checked
from agent.services.agent_seats.queries import _seat_detail
from agent.services.errors import Conflict, NotFound
from agent.setup_assistant import PROPOSAL_KINDS, SetupContext, Turn
from agent.transactions import connection, transactional

NOT_INSTALLED = "assistant_not_installed"
_MAX_SUGGESTIONS = 6


def _context(detail: dict[str, Any]) -> SetupContext:
    seat = uuid.UUID(detail["id"])
    with connection().cursor() as cur:
        cur.execute("SELECT f.key, d.preauthorized, d.preauthorized_when_description "
                    "FROM delegations d JOIN system_functions f ON f.id = d.function_id "
                    "WHERE d.seat_id = %s AND d.revoked_at IS NULL", (seat,))
        rows = cur.fetchall()
        preauthorized = {r["key"]: bool(r["preauthorized"]) for r in rows}
        rules = {r["key"]: r["preauthorized_when_description"] for r in rows}
        cur.execute("SELECT p.item_deadline_hours, p.memory, o.title FROM positions p "
                    "JOIN positions o ON o.id = p.reports_to WHERE p.id = %s", (seat,))
        row = cur.fetchone()
    if row is None:  # an agent seat always reports to a seat; retired between reads
        raise NotFound("agent seat", detail["id"])
    specs = declarations()
    known = set(detail["delegated"]) | set(detail["delegable"])
    return SetupContext(
        seat_id=detail["id"], title=detail["title"], reports_to=row["title"],
        delegated={k: {"limit": detail["limits"].get(k),
                       "preauthorized": preauthorized.get(k, False), "rule": rules.get(k)}
                   for k in detail["delegated"]},
        subscriptions=detail["subscriptions"], budgets=detail["budgets"],
        deadline_hours=row["item_deadline_hours"], delegable=detail["delegable"],
        subscribable=detail["subscribable"], piles=detail["piles"],
        capabilities={k: {"risk": s.risk} for k in sorted(known) if (s := specs.get(k)) is not None},
        description=detail["description"] or "",
        memory=row["memory"],
        anchors=tuple({"kind": a.to, "trigger": a.trigger} for a in ANCHORS),
        open_loops=describe_open_loops(detail["id"]), gap_topics=tuple(gap_topics()),
    )


def _live_events() -> frozenset[str]:
    with connection().cursor() as cur:
        cur.execute("SELECT key FROM system_events WHERE retired_at IS NULL")
        return frozenset(r["key"] for r in cur.fetchall())


@transactional
def _read_context(principal: Principal, seat_id: str) -> SetupContext:
    return _context(_seat_detail(principal, seat_id))


@transactional
def _check(proposal: Any, context: SetupContext) -> dict[str, Any]:
    return checked(proposal, context, _live_events())


def _pending(accepted: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Any], ...]:
    """The proposals the person accepted and has not applied yet, as the client sent
    them back: only their shape is checked, since they change nothing."""
    return tuple(dict(p) for p in accepted
                 if isinstance(p, Mapping) and p.get("kind") in PROPOSAL_KINDS)


@requires("org_agent:converse", risk="read", entity="seat_id")
def converse(principal: Principal, seat_id: str, turns: Sequence[Turn],
             pending: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """Talk with the setup assistant about an agent seat you manage. It answers,
    and may propose one change, checked against what the seat could be given;
    nothing is stored or changed until you apply it from the seat's own page.
    ``pending`` is what you have accepted in this conversation but not applied:
    the assistant is told, and a proposal repeating one is not offered again."""
    if not setup_assistant.installed():
        raise Conflict("no setup assistant is installed here — change the agent seat on its page",
                       code=NOT_INSTALLED)
    context = dataclasses.replace(_read_context(principal, seat_id), pending=_pending(pending))
    reply = setup_assistant.ask(context, turns)  # nothing held while the model answers
    text, proposal = reply.text, None
    if reply.proposal is not None:
        try:
            proposal = _check(reply.proposal, context)
        except InvalidProposal as err:
            text = f"I can't offer that change: {err}."
        if proposal in context.pending:  # already accepted here (CRADLE-DECISIONS.md #70)
            proposal = None
    suggestions = [s for s in reply.suggestions if isinstance(s, str) and s.strip()]
    return {"text": text, "suggestions": suggestions[:_MAX_SUGGESTIONS], "proposal": proposal}
