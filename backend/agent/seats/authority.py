"""What an agent seat may do, told to it in plain words on every turn.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("An agent is told its
authority") and CRADLE-DECISIONS.md #86.

Generated, never hand-written: the lines come from the same resolved
``Permissions`` and capability declarations the gate checks the agent's calls
against — its tools, each delegation's limits in the words a person approved
them as, what asks first, what it cannot see and its budget left. A job
description that restated them would go stale the day a delegation changed.
A system read for the seat runtime, like ``profile.py``: the agent is already
resolved, and nothing here leaves the process.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence

from agent.authz import compute, ledger
from agent.authz.capabilities import capability_of
from agent.authz.decisions import agent_always
from agent.authz.limits import needs_confirmation
from agent.authz.permissions import Budget, RowFilter
from agent.authz.principal import Principal
from agent.seats import gaps
from agent.tools import CustomTool
from agent.transactions import connection, transactional

#: At most this many tools are listed one by one; the rest are counted.
MAX_TOOLS = 40

_THIS = {"day": "today", "week": "this week", "month": "this month"}
_ASKS = {
    "irreversible": "it cannot be undone",
    "external and not pre-authorized": "it reaches outside the organization",
    "unclassified": "it is not classified yet",
}
_ELSE = ("Anything not listed here is outside your seat. When your work needs it, "
         "ask your owner; never look for another way round.")


def describe_authority(principal: Principal, tools: Sequence[CustomTool]) -> str:
    """The statement for ``principal`` acting in its seat, ``tools`` being what the
    adapter offers it now."""
    permissions = principal.permissions
    budgets = () if permissions is None else permissions.budgets
    spent = (_spent(principal.seat_id, {b.metric for b in budgets})
             if budgets and principal.seat_id else {})
    return render_authority(principal, tools, spent)


def render_authority(principal: Principal, tools: Sequence[CustomTool],
                     spent: Mapping[str, Mapping[str, float]]) -> str:
    """The statement from what is already read: ``spent`` is the ledger's totals
    by period and metric (``ledger.lock_and_read``)."""
    permissions = principal.permissions
    if permissions is None or not tools:
        return "You have no tools for the organization's records.\n" + _ELSE
    always = agent_always()
    own: list[str] = []
    standing: list[str] = []
    for tool in tools:
        spec = capability_of(tool.handler)
        if spec is None:
            continue
        if spec.key in always:
            standing.append(tool.name)
            continue
        own.append(f"- {tool.name}: {_first_sentence(tool.description)}")
        own.extend(f"  Limit: {c.description}" for c in permissions.conditions_for(spec.key))
        reason = needs_confirmation(spec, principal)
        if reason is not None:
            own.append(f"  Asks first: each call goes to your owner for approval "
                       f"({_ASKS.get(reason, reason)}).")
        elif (rule := permissions.rules.get(spec.key)) is not None and spec.risk == "external":
            own.append(f"  Without asking when: {rule.condition.description.rstrip('. ')}. Otherwise each "
                       "call goes to your owner for approval.")
        elif spec.risk == "external":
            own.append("  Pre-authorized: you may use it without asking, within its limits.")
    lines = ["Your owner delegated these to you:"] if own else []
    lines.extend(_capped(own))
    if standing:
        lines.append("Always yours: " + ", ".join(standing) + ".")
    if "report_gap" in standing:
        lines.extend(_gap_topics())
    lines.extend(_hidden(permissions.denied_columns, permissions.row_filters))
    lines.extend(_budgets(permissions.budgets, spent, compute.at_cap(permissions)))
    lines.append(_ELSE)
    return "\n".join(lines)


def _gap_topics() -> list[str]:
    topics = gaps.described()
    if not topics:
        return []
    return ["Gap topics for report_gap:",
            *(f"- {t['topic']}: {t['description']}" for t in topics)]


def _first_sentence(text: str) -> str:
    text = " ".join(text.split())
    end = text.find(". ")
    return text if end < 0 else text[:end + 1]


def _capped(lines: list[str]) -> list[str]:
    """At most ``MAX_TOOLS`` tools, each with its own indented lines."""
    starts = [i for i, line in enumerate(lines) if line.startswith("- ")]
    if len(starts) <= MAX_TOOLS:
        return lines
    return [*lines[:starts[MAX_TOOLS]],
            f"- and {len(starts) - MAX_TOOLS} more tools, each described when offered."]


def _hidden(denied: Mapping[str, frozenset[str]], filters: Mapping[str, RowFilter],
            ) -> list[str]:
    lines = [f"- {resource}: the fields {', '.join(sorted(columns))} are hidden from you."
             for resource, columns in sorted(denied.items()) if columns]
    lines.extend(f"- {resource}: you see only some of these records."
                 for resource in sorted(filters))
    return ["What you cannot see:", *lines] if lines else []


def _budgets(budgets: Sequence[Budget], spent: Mapping[str, Mapping[str, float]],
             at_cap: str) -> list[str]:
    lines = []
    for budget in budgets:
        used = spent.get(budget.period, {}).get(budget.metric, 0.0)
        lines.append(f"- {budget.metric}: {used:g} of {budget.cap:g} used "
                     f"{_THIS.get(budget.period, budget.period)}, "
                     f"{max(budget.cap - used, 0):g} left. "
                     + _AT_CAP[budget.metric == ledger.TOKENS and at_cap == compute.MEASURE])
    return ["Your budget:", *lines] if lines else []


#: What happens at a cap: every budget stops new work, but a ``tokens`` budget
#: may be measured only (CRADLE-DECISIONS.md #90).
_AT_CAP = {False: "At the cap you start no new work.",
           True: "It is measured, not enforced: at the cap you carry on."}


@transactional
def _spent(seat_id: str, metrics: set[str]) -> dict[str, dict[str, float]]:
    """The seat's ledger totals for the current periods — read, never locked."""
    with connection().cursor() as cur:
        return ledger.lock_and_read(cur, str(uuid.UUID(seat_id)), (), metrics)
