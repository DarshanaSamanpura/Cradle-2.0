"""Would this be allowed? — the gate's answer for an agent's action, without acting.

DERIVED FROM CRADLE-DECISIONS.md #94 (stage C, item 6; the developer chose on
2026-10-19 that people ask it, not the agent). A person who manages an agent
seat names a capability and its arguments; the answer is what the gate would do
if the seat's agent made that call now: allowed, sent for approval, refused or
stopped, with the reason and, for an approval, the seat it would go to.

The answer is the gate's own, never a copy of it: the stop switches as the tool
adapter reads them, then the seat's permissions, then ``limits.assess`` — the
checks ``limits.reserve`` runs on a real call, in its order. Nothing is counted,
locked, written or sent; the question's own audit entry is the only trace.
"""

from __future__ import annotations

import inspect
import uuid
from typing import Any, Literal

from agent.authz import Principal, requires
from agent.authz.capabilities import declarations
from agent.authz.ledger import TOKENS
from agent.authz.limits import (
    BeyondLimits,
    BudgetExhausted,
    ConfirmationRequired,
    SentToOwner,
    TooFast,
    assess,
    call_arguments,
    rule_for,
)
from agent.seats import control
from agent.services.agent_seats._manage import seat_agent
from agent.services.authz_admin._shared import require_human
from agent.services.errors import Invalid, NotFound
from agent.services.inbox._execute import capability_function
from agent.transactions import connection, transactional

Verdict = Literal["allowed", "needs_approval", "refused", "stopped"]


@requires("org_agent:dry_run", risk="read", entity="seat_id",
          audit_fields=("verdict",))
@transactional
def dry_run(principal: Principal, seat_id: str, capability: str,
            arguments: dict[str, Any]) -> dict[str, Any]:
    """Ask whether an agent seat you manage could make a call now — a capability
    and its arguments — and get the gate's answer: allowed, sent for approval,
    refused or stopped, and why. Nothing is done, counted or sent."""
    require_human(principal)
    if declarations().get(capability) is None:
        raise NotFound("capability", capability)
    with connection().cursor() as cur:
        agent = seat_agent(cur, principal, seat_id, "ask what this agent seat may do")
    stop = control.stopped(str(agent.seat_id))
    if stop is not None:
        return _answer("stopped", {"kind": "stopped", "detail": _stopped(stop),
                                   "stop": control.described(stop)})
    if agent.permissions is None or not agent.permissions.allows(capability):
        return _answer("refused", {"kind": "not_delegated",
                                   "detail": f"{capability} is not delegated to this agent"})
    spec = declarations()[capability]
    refusal = assess(spec, agent, _bound(agent, capability, arguments))
    if refusal is None:
        rule = rule_for(spec, agent)
        return _answer("allowed", None if rule is None else {
            "kind": "rule", "detail": f"pre-approved: {rule.condition.description}",
            "rule": {"description": rule.condition.description,
                     "expression": rule.condition.expression}})
    verdict: Verdict = "needs_approval" if refusal.proposes else "refused"
    approver = _approver(str(agent.seat_id)) if verdict == "needs_approval" else None
    return _answer(verdict, _reason(refusal), approver)


def _bound(agent: Principal, capability: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """The call's arguments as the gate would see them, defaults included; arguments
    the capability does not take, or lacks, are refused as the call would be."""
    func = capability_function(capability)
    try:
        return call_arguments(inspect.unwrap(func), agent, (), arguments)
    except TypeError as err:
        raise Invalid(f"{capability}: {err}") from None


def _reason(refusal: SentToOwner) -> dict[str, Any]:
    reason: dict[str, Any] = {"detail": str(refusal)}
    if isinstance(refusal, BeyondLimits):
        reason |= {"kind": "limit", "limit": {"description": refusal.condition.description,
                                              "expression": refusal.condition.expression}}
    elif isinstance(refusal, ConfirmationRequired):
        reason |= {"kind": "risk", "risk": refusal.risk}
    elif isinstance(refusal, BudgetExhausted):
        budget = refusal.budget
        reason |= {"kind": "compute" if budget.metric == TOKENS else "budget",
                   "budget": {"metric": budget.metric, "period": budget.period,
                              "cap": budget.cap}}
    elif isinstance(refusal, TooFast):
        reason |= {"kind": "rate"}
    else:
        reason |= {"kind": refusal.kind}
    return reason


def _approver(seat_id: str) -> dict[str, Any] | None:
    """The seat an approval item would show at: the agent seat's own seat above, or —
    vacant — the nearest occupied seat above that (INBOX.md §7). A person's own
    agents report to their implicit seat, which is theirs."""
    with connection().cursor() as cur:
        cur.execute(
            "WITH RECURSIVE up(id, depth) AS ("
            "  SELECT reports_to, 1 FROM positions WHERE id = %s"
            "  UNION ALL SELECT p.reports_to, up.depth + 1 FROM positions p"
            "  JOIN up ON p.id = up.id WHERE p.reports_to IS NOT NULL AND up.depth < 64) "
            "SELECT p.id, p.title, COALESCE(hu.email, iu.email) AS email "
            "FROM up JOIN positions p ON p.id = up.id AND p.retired_at IS NULL "
            "LEFT JOIN position_holders h ON h.position_id = p.id AND h.until IS NULL "
            "LEFT JOIN users hu ON hu.id = h.holder_id "
            "LEFT JOIN users iu ON iu.id = p.implicit_for "
            "WHERE h.holder_id IS NOT NULL OR p.implicit_for IS NOT NULL "
            "ORDER BY up.depth, h.since NULLS LAST LIMIT 1",
            (uuid.UUID(seat_id),),
        )
        row = cur.fetchone()
    if row is None:
        return None
    return {"seat_id": str(row["id"]), "title": row["title"], "holder": row["email"]}


def _stopped(stop: control.Stop) -> str:
    who = "every agent in this organization is" if stop.scope == "tenant" else "this agent is"
    return f"{who} stopped by {stop.by or 'Cradle'}: {stop.reason}"


def _answer(verdict: Verdict, reason: dict[str, Any] | None,
            approver: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"verdict": verdict, "reason": reason, "approver": approver}
