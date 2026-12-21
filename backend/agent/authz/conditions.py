"""Conditions — an agent's limits, as CEL expressions checked at the gate.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Limits: conditions on the
delegation, at the gate") and CRADLE-DECISIONS.md #21, #30.

A condition reads the call's arguments and the agent seat's running totals:

    args.total <= 25000 && week.prepared_total + args.total <= 50000

CEL (``cel-expr-python``, the CEL team's own library over the C++ engine) is
sandboxed and side-effect free, has no loops beyond bounded macros, and stops at
an iteration budget — so a manipulated agent passing a huge argument cannot make
the gate spin. This module is the only place that imports it, so changing
engines is a change to this file.

**Fail closed, always.** Anything other than a clean ``true`` — ``false``, an
error value, an exception, a budget overrun, a result that is not a boolean —
means the call is beyond the agent's limits.

**Validated when written, not when first used.** ``validate`` compiles (syntax,
undeclared names, a boolean result) and then dry-runs the expression against
the capability's real argument names and the known ledger metrics, so a typo
like ``args.totl`` is refused when the owner saves it rather than silently
denying every call afterwards.

**Numbers are floating point** (CRADLE-DECISIONS.md #30). CEL has no decimal type and
will not add an integer to a double, so every number in the arguments and the
totals becomes a float before evaluation.
"""

from __future__ import annotations

import functools
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from cel_expr_python import cel

#: The periods a running total is kept for — ``day.<metric>``, ``week.<metric>``,
#: ``month.<metric>`` in an expression. See ``ledger.py``.
PERIODS = ("day", "week", "month")

_T = cel.Type
# Every map holds DYN values. The totals are always floats, but CEL's checker is
# strict about declared types — a DOUBLE compared with the literal 50000 is a
# compile error — while at runtime it compares a double with an int correctly.
_ENV = cel.NewEnv(variables={
    name: _T.Map(_T.STRING, _T.DYN) for name in ("args", "facts", *PERIODS)
})


class InvalidCondition(ValueError):
    """An expression that cannot become a condition, with the reason."""


@functools.lru_cache(maxsize=1024)
def _compiled(expression: str) -> Any:
    return _ENV.compile(expression)


def cel_value(value: Any) -> Any:
    """A Python value as CEL should see it: numbers as floats, containers
    recursively, anything else as its text. ``bool`` is checked before numbers
    because it is an ``int`` in Python."""
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int | float | Decimal):
        return float(value)
    if isinstance(value, Mapping):
        return {str(k): cel_value(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [cel_value(v) for v in value]
    return str(value)


def activation(args: Mapping[str, Any], totals: Mapping[str, Mapping[str, float]],
               facts: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {"args": cel_value(args), "facts": cel_value(facts or {}),
            **{period: cel_value(totals.get(period, {})) for period in PERIODS}}


def holds(expression: str, args: Mapping[str, Any],
          totals: Mapping[str, Mapping[str, float]],
          facts: Mapping[str, Any] | None = None) -> bool:
    """Whether ``expression`` is ``true`` for this call. Never raises."""
    try:
        result = _compiled(expression).eval(data=activation(args, totals, facts))
        return bool(result.type() == _T.BOOL and result.value() is True)
    except Exception:  # noqa: BLE001 — every failure of a limit is a refusal
        return False


def validate(expression: str, params: Iterable[str], metrics: Iterable[str],
             facts: Iterable[str] = ()) -> str:
    """The expression, stripped, if it can be a condition for a capability taking
    ``params`` with ledger ``metrics`` and ``facts`` known; ``InvalidCondition``
    otherwise."""
    from agent.authz.facts import referenced

    text = expression.strip()
    if not text:
        raise InvalidCondition("a condition cannot be empty")
    unknown = referenced([text]) - set(facts)
    if unknown:
        raise InvalidCondition(f"no such fact: {', '.join(sorted(unknown))} — facts are "
                               "declared in code with @fact")
    try:
        compiled = _ENV.compile(text)
    except Exception as err:  # noqa: BLE001 — the library reports every compile error so
        raise InvalidCondition(_first_line(err)) from None
    if compiled.return_type() not in (_T.BOOL, _T.DYN):
        raise InvalidCondition("a condition must be a yes-or-no test, such as a comparison")
    sample = activation({p: 0.0 for p in params},
                        {period: {m: 0.0 for m in metrics} for period in PERIODS},
                        dict.fromkeys(facts, 0.0))
    try:
        result = compiled.eval(data=sample)
    except Exception as err:  # noqa: BLE001
        raise InvalidCondition(_first_line(err)) from None
    if result.type() == _T.ERROR and "not found" in str(result.value()).lower():
        raise InvalidCondition(f"{result.value()} — only the capability's arguments "
                               f"({', '.join(sorted(params)) or 'none'}) and ledger metrics "
                               f"({', '.join(sorted(metrics)) or 'none'}) can be used")
    return text


def _first_line(err: Exception) -> str:
    return str(err).strip().splitlines()[0][:300]


# ── Subscription filters (EVENT-DRIVEN-WORK.md §3) ──────────────────

_FILTER_ENV = cel.NewEnv(variables={"event": _T.Map(_T.STRING, _T.DYN), "body": _T.DYN})

#: What a filter's ``event`` holds — the header facts, never the actor's identity.
EVENT_FIELDS = ("capability", "outcome", "entity_type", "entity_id", "actor_kind")


@functools.lru_cache(maxsize=1024)
def _compiled_filter(expression: str) -> Any:
    return _FILTER_ENV.compile(expression)


def filter_holds(expression: str, event: Mapping[str, Any], body: Any) -> bool:
    """Whether a subscription's filter passes this subscriber's copy of an event.
    Anything but a clean ``true`` is false — a broken filter wakes nobody."""
    try:
        result = _compiled_filter(expression).eval(
            data={"event": cel_value(event), "body": cel_value(body)})
        return bool(result.type() == _T.BOOL and result.value() is True)
    except Exception:  # noqa: BLE001 — a failing filter routes nothing
        return False


def validate_filter(expression: str) -> str:
    """The filter, stripped, if it compiles to a yes-or-no test over ``event`` and
    ``body``; ``InvalidCondition`` otherwise. Body fields cannot be checked when
    written — the body is whatever the capability returns — so a filter naming a
    missing field simply never passes."""
    text = expression.strip()
    if not text:
        raise InvalidCondition("a filter cannot be empty")
    try:
        compiled = _FILTER_ENV.compile(text)
    except Exception as err:  # noqa: BLE001
        raise InvalidCondition(_first_line(err)) from None
    if compiled.return_type() not in (_T.BOOL, _T.DYN):
        raise InvalidCondition("a filter must be a yes-or-no test, such as a comparison")
    return text
