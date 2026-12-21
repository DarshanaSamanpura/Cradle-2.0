"""Piles — the records waiting for a seat, by their state, not by their events.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §7 and CRADLE-DECISIONS.md #32.

Events are the fast path and can go missing; a record's state cannot. A pile is
the read-only query that says which records are in the state a seat works on —
"filed, unmatched invoices" — and since when. Cradle has no business tables, so
a project declares each pile, like a fact:

    @pile("invoice:unmatched")
    def unmatched(conn, seat) -> Iterable[tuple[str, datetime | None]]:
        ...  # (invoice id, in this state since) — bounded, read-only

"Since" is a moment with a zone, a time without one (the organization's
wall-clock time, ``BUSINESS_TIMEZONE``) or a date (the start of that day there);
``business_time.as_instant`` reads all three (CRADLE-DECISIONS.md #74).

The name is ``<resource>:<state>``: the resource names the case (``invoice:4471``).
``seat`` is the seat's agent principal, with its permissions resolved, so a pile
can keep to the seat's own rows; the agent reads each record through its own
capability anyway. A pile is reviewed, committed project code — never something
a model writes.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date, datetime
from typing import Any

PileFunction = Callable[[Any, Any], Iterable[tuple[str, datetime | date | None]]]

_NAME = re.compile(r"^[a-z][a-z0-9_]*:[a-z][a-z0-9_]*$")
_PILES: dict[str, PileFunction] = {}


def pile(name: str) -> Callable[[PileFunction], PileFunction]:
    """Declare a pile a subscription can name."""
    if not _NAME.match(name):
        raise ValueError(f"pile name {name!r} must be '<resource>:<state>', lowercase")

    def register(function: PileFunction) -> PileFunction:
        existing = _PILES.get(name)
        if existing is not None and existing is not function:
            raise ValueError(f"pile {name!r} is declared twice")
        _PILES[name] = function
        return function

    return register


def known_piles() -> frozenset[str]:
    return frozenset(_PILES)


def described() -> list[dict[str, str | None]]:
    """Every pile with the first line of its docstring — for the subscribe form."""
    return [{"name": name, "description": _first_line(function.__doc__)}
            for name, function in sorted(_PILES.items())]


def _first_line(doc: str | None) -> str | None:
    return doc.strip().splitlines()[0] if doc and doc.strip() else None


def get(name: str) -> PileFunction | None:
    return _PILES.get(name)


def resource_of(name: str) -> str:
    return name.split(":", 1)[0]
