"""Judging one row against one predicate, in Python, the way SQL would.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Data in the body, enforced at
delivery").

An event body is judged here; a table is judged by the compiled SQL. If the two
ever disagreed in the permissive direction, a row hidden from a query would be
visible through a subscription.

**The problem is that a body has lost its column types.** ``Decimal`` travels as
a string (``"95000.00"``), timestamps as ISO strings, and predicate values come
out of ``jsonb`` — so a timestamp predicate is a string too. Given two strings,
Python cannot know whether the column was text, numeric or a timestamp, and the
three answer differently: ``"95000.00" <> "95000"`` is true as text and false as
numbers. Naively, "not equal" then admits a row SQL would exclude.

**The rule: admit only when every plausible reading admits.** Each pair of
values is read in every way it could have been typed in the database:

* same JSON kind — that kind; two strings additionally as numbers when both
  parse as numbers, and as instants when both parse as timezone-aware ISO
  timestamps (compared in UTC);
* a number and a numeric string — as numbers, the way PostgreSQL casts;
* anything else — no reading at all, as SQL would refuse the comparison.

An operator admits only if it holds under every reading, and fails closed when
there is none. ``eq`` and ``ne`` are therefore not negations of each other when
the readings disagree: both deny. Ambiguity costs a missed delivery, never a
leak.
"""

from __future__ import annotations

import operator
import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

Reading = tuple[Any, Any]

_NUMBER_RE = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")

_COMPARE: dict[str, Callable[[Any, Any], bool]] = {
    "eq": operator.eq,
    "ne": operator.ne,
    "lt": operator.lt,
    "lte": operator.le,
    "gt": operator.gt,
    "gte": operator.ge,
}


def _kind(value: Any) -> str:
    if isinstance(value, bool):
        return "bool"  # before int: a bool is an int to Python, not to SQL
    if isinstance(value, (int, float, Decimal)):
        return "number"
    if isinstance(value, str):
        return "text"
    return "other"


def _as_number(value: Any) -> Decimal | None:
    if _kind(value) == "number":
        return Decimal(str(value))
    if isinstance(value, str) and _NUMBER_RE.match(value):
        try:
            return Decimal(value)
        except InvalidOperation:  # pragma: no cover — the regex admits only valid forms
            return None
    return None


def _as_instant(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else None


def readings(actual: Any, expected: Any) -> list[Reading]:
    """Every typed reading under which ``actual`` and ``expected`` compare."""
    kind_a, kind_e = _kind(actual), _kind(expected)
    if kind_a == kind_e == "text":
        return _text_readings(actual, expected)
    if kind_a == kind_e and kind_a in ("bool", "number"):
        return [(actual, expected) if kind_a == "bool"
                else (Decimal(str(actual)), Decimal(str(expected)))]
    if {kind_a, kind_e} == {"number", "text"}:
        a, e = _as_number(actual), _as_number(expected)
        return [] if a is None or e is None else [(a, e)]
    return []


def _text_readings(actual: str, expected: str) -> list[Reading]:
    found: list[Reading] = [(actual, expected)]
    a_num, e_num = _as_number(actual), _as_number(expected)
    if a_num is not None and e_num is not None:
        found.append((a_num, e_num))
    a_time, e_time = _as_instant(actual), _as_instant(expected)
    if a_time is not None and e_time is not None:
        found.append((a_time, e_time))
    return found


def holds(op: str, actual: Any, expected: Any) -> bool:
    """``actual <op> expected`` under every reading; False if there is none.

    NULL on either side is unknown, and unknown excludes — SQL's rule.
    """
    if actual is None or expected is None:
        return False
    found = readings(actual, expected)
    compare = _COMPARE[op]
    return bool(found) and all(compare(a, e) for a, e in found)


def in_list(op: str, actual: Any, values: list[Any]) -> bool:
    """``= ANY`` / ``<> ALL``, with SQL's treatment of NULL and the empty list.

    ``in`` admits when the value is definitely equal to some item; ``not_in``
    when it is definitely different from every item. "Definitely" means under
    every reading, so an ambiguous item denies either way.
    """
    if op == "in":
        return any(holds("eq", actual, v) for v in values)
    if not values:
        return True  # `x <> ALL('{}')` is true for every x, NULL included
    return all(holds("ne", actual, v) for v in values)
