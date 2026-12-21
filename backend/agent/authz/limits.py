"""The agent gate — risk classes, limits and the ledger, around every call.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 and CRADLE-DECISIONS.md #21, #30.

``@requires`` calls ``within_limits`` around the service, after the permission
check. First the **risk gate** (CRADLE-DECISIONS.md #22): an agent calling an
``irreversible`` or unclassified capability, or an ``external`` one not
pre-authorized, raises ``ConfirmationRequired``. Then the **limits**: for a
person nothing more happens. Every agent call is counted — 1 to ``calls``
(#65), plus whatever the capability's ``ledger`` declares — so it **reserves**: a
short unit of work locks and reads the seat's totals, checks every condition,
adds the call's amounts to the ledger and commits — before the service runs.
If the service then raises, the amounts are given back in another short unit.
So the seat's ledger lock is never held while the service works — a model
call or an outside service included (CRADLE-DECISIONS.md #47, #63) — and two
calls still cannot both pass a budget the first one used up. A process that
dies between the reservation and the release over-counts by that one call: the
safe direction for a budget.

The checks are shared by ``reserve`` and ``assess`` — the dry run
(CRADLE-DECISIONS.md #94) — so the answer "would this be allowed?" and what the
call then meets cannot drift apart.

A failed condition is **not** a refusal. ``BeyondLimits`` says the agent may do
this kind of thing but not this one alone: the inbox (Major Task 4) turns it
into an item for the agent's owner, carrying the call exactly as proposed.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from agent.authz import ledger
from agent.authz.conditions import holds
from agent.authz.permissions import Budget, Condition, Rule

if TYPE_CHECKING:
    from agent.authz.capabilities import CapabilitySpec


class SentToOwner(Exception):  # noqa: N818 — names the outcome, not an error
    """An agent's call it may not make alone. The adapter turns one into an item
    in its owner's inbox (``INBOX.md`` §4), holding the call exactly as proposed.

    ``correlation_id`` is the refused call's, so the item can show what the agent
    did from the audit log rather than from its own account.
    """

    kind = ""
    #: Whether the item holds the call as a proposal a person can approve.
    proposes = True
    #: One open item per this key, instead of one per distinct call.
    dedupe: str | None = None

    #: The case the refused call was about — ``invoice:4471`` — when its capability
    #: declares its entity, so the item shows in that case's view.
    case_ref: str | None = None

    def __init__(self, message: str, capability: str, proposed: Mapping[str, Any]) -> None:
        from agent.events.correlation import current

        super().__init__(message)
        self.capability = capability
        self.proposed = dict(proposed)
        self.correlation_id = current()


class BeyondLimits(SentToOwner):
    """The agent holds the capability, but this call is beyond its limits."""

    kind = "beyond_limits"

    def __init__(self, capability: str, condition: Condition, proposed: Mapping[str, Any],
                 ) -> None:
        super().__init__(f"{capability} is beyond your limits: {condition.description}",
                         capability, proposed)
        self.condition = condition


class ConfirmationRequired(SentToOwner):
    """An agent called an irreversible, unclassified or not pre-authorized external
    capability: a person must confirm it (CRADLE-DECISIONS.md #22)."""

    kind = "confirmation"

    def __init__(self, capability: str, risk: str, proposed: Mapping[str, Any]) -> None:
        super().__init__(f"{capability} is {risk}: a person confirms it before it runs",
                         capability, proposed)
        self.risk = risk


class BudgetExhausted(SentToOwner):
    """The agent seat has spent its budget for the period: it starts no new work
    until its owner raises the cap or the period turns (CRADLE-DECISIONS.md #25). One
    item per budget and period, and no proposal — the owner's answer is the cap,
    not this call."""

    kind = "budget"
    proposes = False

    def __init__(self, capability: str, budget: Budget, spent: float, seat: str,
                 proposed: Mapping[str, Any], starts: Mapping[str, date] | None = None) -> None:
        super().__init__(f"the {ledger.ADJECTIVE[budget.period]} budget for {budget.metric} "
                         f"is spent "
                         f"({spent:g} of {budget.cap:g}) — no new work until it is raised",
                         capability, proposed)
        self.budget = budget
        start = (starts or ledger.period_starts())[budget.period]
        self.dedupe = f"budget:{seat}:{budget.metric}:{budget.period}:{start}"


class TooFast(SentToOwner):
    """The agent seat raised events faster than its limit allows (CRADLE-DECISIONS.md
    #93): this call is refused before it runs. One item an hour, no proposal; when the
    breaker trips, the item says the seat was stopped."""

    kind = "budget"
    proposes = False

    def __init__(self, capability: str, seat: str, per_minute: int, stopped: str | None,
                 proposed: Mapping[str, Any]) -> None:
        if stopped is None:
            message = (f"raising events faster than the limit of {per_minute} a minute — "
                       "finish this run and wait")
        else:
            message = f"stopped by Cradle: {stopped}. A person resumes it"
        super().__init__(message, capability, proposed)
        hour = datetime.now(UTC).strftime("%Y-%m-%dT%H")
        self.dedupe = (f"rate:{seat}:{hour}" if stopped is None
                       else f"rate-stop:{seat}:{datetime.now(UTC).isoformat()}")


def _too_fast(spec: CapabilitySpec, seat: str, arguments: Mapping[str, Any], *,
              counting: bool = True) -> None:
    """Refuse a call that emits past the seat's event limit, and trip the breaker —
    or, not ``counting`` (a dry run), say only whether it would be refused."""
    from agent.authz import event_rate

    if not counting:
        if not event_rate.would_admit(seat):
            raise TooFast(spec.key, seat, event_rate.limits().per_minute, None, arguments)
        return
    verdict = event_rate.admit(seat)
    if verdict.admitted:
        return
    stopped = None
    if verdict.tripped:
        event_rate.stop_seat(seat)
        stopped = event_rate.breaker_reason()
    raise TooFast(spec.key, seat, event_rate.limits().per_minute, stopped, arguments)


def _with_case(refusal: SentToOwner, spec: CapabilitySpec,
               arguments: Mapping[str, Any]) -> SentToOwner:
    entity = None if spec.entity is None else arguments.get(spec.entity)
    if entity is not None:
        refusal.case_ref = f"{spec.key.split(':', 1)[0]}:{entity}"
    return refusal


def needs_confirmation(spec: CapabilitySpec, principal: Any) -> str | None:
    """The reason an agent may not make this call alone, by risk class — or None.
    People are never stopped here: the risk gate exists to contain agents."""
    if getattr(principal, "kind", None) != "agent":
        return None
    if spec.risk is None:
        return "unclassified"
    if spec.risk == "irreversible":
        return "irreversible"
    permissions = principal.permissions
    if spec.risk == "external" and (permissions is None or not spec.preauthorizable
                                    or spec.key not in permissions.preauthorized):
        return "external and not pre-authorized"
    return None


def known_metrics() -> frozenset[str]:
    """``calls``, ``tokens``, and every ledger metric some loaded capability adds to."""
    from agent.authz.capabilities import declarations

    declared = (m for spec in declarations().values() for m in spec.ledger)
    return frozenset({*ledger.BUILT_IN, *declared})


def call_arguments(func: Callable[..., Any], principal: Any, args: tuple[Any, ...],
                   kwargs: Mapping[str, Any]) -> dict[str, Any]:
    """The call's arguments by name, defaults included, without the principal."""
    bound = inspect.signature(func).bind(principal, *args, **kwargs)
    bound.apply_defaults()
    return dict(list(bound.arguments.items())[1:])


def _amounts(spec: CapabilitySpec, arguments: Mapping[str, Any]) -> dict[str, float]:
    """What this call adds: an argument's value, or a constant — 1 to count calls."""
    try:
        return {metric: float(arguments[source] if isinstance(source, str) else source)
                for metric, source in spec.ledger.items()}
    except (TypeError, ValueError) as err:
        raise ValueError(f"{spec.key}: a ledger amount must be a number — {err}") from err


def _check_budgets(spec: CapabilitySpec, budgets: tuple[Budget, ...],
                   totals: Mapping[str, Mapping[str, float]], seat: str,
                   arguments: Mapping[str, Any], starts: Mapping[str, date]) -> None:
    for budget in budgets:
        spent = totals[budget.period].get(budget.metric, 0.0)
        if spent >= budget.cap:
            raise BudgetExhausted(spec.key, budget, spent, seat, arguments, starts)


def _check_conditions(spec: CapabilitySpec, conditions: tuple[Condition, ...],
                      totals: Mapping[str, Mapping[str, float]],
                      arguments: Mapping[str, Any], rule: Rule | None = None) -> None:
    """The limits, then the pre-approval rule (CRADLE-DECISIONS.md #95): a call the
    rule does not cover asks a person, as one with no pre-authorization would. A
    rule never lifts a limit — they are checked first, whatever it says."""
    from agent.authz.facts import compute, referenced
    from agent.transactions import connection

    expressions = [c.expression for c in conditions]
    if rule is not None:
        expressions.append(rule.condition.expression)
    needed = referenced(expressions)
    facts = compute(connection(), needed, arguments) if needed else {}
    for condition in conditions:
        if not holds(condition.expression, arguments, totals, facts):
            raise BeyondLimits(spec.key, condition, arguments)
    if rule is not None and not holds(rule.condition.expression, arguments, totals, facts):
        raise ConfirmationRequired(
            spec.key, f"external and outside its rule ({rule.condition.description})", arguments)


def rule_for(spec: CapabilitySpec, principal: Any) -> Rule | None:
    """The rule an agent's external call is pre-approved under, if any."""
    permissions = getattr(principal, "permissions", None)
    if spec.risk != "external" or permissions is None:
        return None
    return permissions.rules.get(spec.key)


@dataclass(frozen=True)
class Reservation:
    """Amounts already counted against a seat for a call still running, and the
    periods they were counted in — a release after midnight still returns them
    to the day they came from (CRADLE-DECISIONS.md #73)."""

    seat: str
    amounts: Mapping[str, float]
    starts: Mapping[str, date] = field(default_factory=dict)
    #: The ``preapproved_calls`` row for a call that runs under its rule (#95).
    rule_use: str | None = None


def _check_risk(spec: CapabilitySpec, principal: Any, arguments: Mapping[str, Any]) -> None:
    risk = needs_confirmation(spec, principal)
    if risk is not None:
        raise _with_case(ConfirmationRequired(spec.key, risk, arguments), spec, arguments)


def _in_seat(principal: Any) -> bool:
    """Only agent seats are counted: the ledger, its limits and its budgets are a seat's."""
    return getattr(principal, "kind", None) == "agent" and principal.seat_id is not None


def _metrics(principal: Any) -> frozenset[str]:
    from agent.authz import compute

    return known_metrics() | {b.metric for b in compute.binding(principal.permissions)}


def _check_totals(spec: CapabilitySpec, principal: Any, totals: Mapping[str, Mapping[str, float]],
                  arguments: Mapping[str, Any], starts: Mapping[str, date]) -> Rule | None:
    """The budgets, the conditions, then the pre-approval rule, against the seat's
    totals before this call. Returns the rule the call runs under, if any."""
    from agent.authz import compute

    agent = principal.permissions
    rule = rule_for(spec, principal)
    try:
        _check_budgets(spec, compute.binding(agent), totals, principal.seat_id, arguments, starts)
        _check_conditions(spec, agent.conditions_for(spec.key), totals, arguments, rule)
    except SentToOwner as refusal:
        raise _with_case(refusal, spec, arguments) from None
    return rule


def _record_rule_use(cur: Any, principal: Any, spec: CapabilitySpec, rule: Rule,
                     arguments: Mapping[str, Any]) -> str:
    """One ``preapproved_calls`` row: this call runs without asking, under ``rule``."""
    import uuid

    from agent.events.correlation import current

    entity = None if spec.entity is None else arguments.get(spec.entity)
    case_ref = None if entity is None else f"{spec.key.split(':', 1)[0]}:{entity}"
    cur.execute(
        "INSERT INTO preapproved_calls (tenant_id, seat_id, delegation_id, capability, "
        "case_ref, correlation_id) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (principal.tenant_id, uuid.UUID(principal.seat_id), uuid.UUID(rule.id), spec.key,
         case_ref, current()),
    )
    return str(cur.fetchone()["id"])


def reserve(spec: CapabilitySpec, func: Callable[..., Any], principal: Any,
            args: tuple[Any, ...], kwargs: Mapping[str, Any]) -> Reservation | None:
    """The risk gate, the conditions and the budgets — and, if they pass, the
    call's amounts counted, in a short unit that commits before the call runs.
    None for a person, or an agent not in a seat: only agent seats are
    counted. Raises the refusals."""
    if needs_confirmation(spec, principal) is not None:
        _check_risk(spec, principal, call_arguments(func, principal, args, kwargs))
    if not _in_seat(principal):
        return None

    from agent.transactions import connection, unit_of_work

    arguments = call_arguments(func, principal, args, kwargs)
    amounts = {**_amounts(spec, arguments), ledger.CALLS: 1.0}
    seat = principal.seat_id
    if spec.risk != "read":
        _too_fast(spec, seat, arguments)
    starts = ledger.period_starts()  # once: checked, counted and released in the same periods
    with unit_of_work(), connection().cursor() as cur:
        totals = ledger.lock_and_read(cur, seat, amounts, _metrics(principal), starts)
        rule = _check_totals(spec, principal, totals, arguments, starts)
        ledger.add(cur, seat, amounts, starts)
        use = None if rule is None else _record_rule_use(cur, principal, spec, rule, arguments)
    return Reservation(seat, amounts, starts, use)


def assess(spec: CapabilitySpec, principal: Any,
           arguments: Mapping[str, Any]) -> SentToOwner | None:
    """What the gate would do with this call now — the refusal ``reserve`` would
    raise, or None — counting, locking and writing nothing (the dry run,
    CRADLE-DECISIONS.md #94). The same checks in the same order; the event limit
    is read, not counted. Runs in the caller's unit of work."""
    from agent.transactions import connection

    try:
        _check_risk(spec, principal, arguments)
        if not _in_seat(principal):
            return None
        if spec.risk != "read":
            _too_fast(spec, principal.seat_id, arguments, counting=False)
        starts = ledger.period_starts()
        with connection().cursor() as cur:
            totals = ledger.lock_and_read(cur, principal.seat_id, (), _metrics(principal),
                                          starts)
        _check_totals(spec, principal, totals, arguments, starts)
    except SentToOwner as refusal:
        return refusal
    return None


def release(reservation: Reservation) -> None:
    """Give a failed call's reserved amounts back, in a short unit of its own."""
    from agent.transactions import connection, unit_of_work

    with unit_of_work(), connection().cursor() as cur:
        ledger.add(cur, reservation.seat, {m: -a for m, a in reservation.amounts.items()},
                   reservation.starts or None)
        if reservation.rule_use is not None:  # the call did not run: nothing ran under the rule
            cur.execute("DELETE FROM preapproved_calls WHERE id = %s", (reservation.rule_use,))


@contextmanager
def within_limits(spec: CapabilitySpec, func: Callable[..., Any], principal: Any,
                  args: tuple[Any, ...], kwargs: Mapping[str, Any]) -> Iterator[None]:
    """Reserve, run the body, and release the reservation if the body raises."""
    reservation = reserve(spec, func, principal, args, kwargs)
    try:
        yield
    except BaseException:
        if reservation is not None:
            release(reservation)
        raise
