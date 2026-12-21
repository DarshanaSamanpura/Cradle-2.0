"""Facts — what a condition needs to know that only the database can tell it.

DERIVED FROM docs/reference/INBOX.md §3 ("Facts a condition needs from the
database") and CRADLE-DECISIONS.md #21, #31.

CEL cannot query anything, deliberately, so "the recipient is a supplier on
record" cannot be written in an expression alone. Project code declares it once:

    @fact("supplier_on_record")
    def supplier_on_record(conn, args) -> bool:
        ...  # a read-only query using the call's arguments

and a condition reads it as ``facts.supplier_on_record``. Facts are reviewed,
committed project code — never something a model writes — so generated code
still never runs in the gate.

Only the facts a condition names are computed, inside the gate's transaction,
from the call's arguments. A fact that raises is simply absent, and an absent
fact fails its condition: facts fail closed, like everything at the gate.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any

log = logging.getLogger(__name__)

FactFunction = Callable[[Any, Mapping[str, Any]], Any]

_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_REFERENCE = re.compile(r"\bfacts\.([a-z][a-z0-9_]*)")
_FACTS: dict[str, FactFunction] = {}


def fact(name: str) -> Callable[[FactFunction], FactFunction]:
    """Declare a fact conditions can read as ``facts.<name>``."""
    if not _NAME.match(name):
        raise ValueError(f"fact name {name!r} must be lowercase snake_case")

    def register(function: FactFunction) -> FactFunction:
        existing = _FACTS.get(name)
        if existing is not None and existing is not function:
            raise ValueError(f"fact {name!r} is declared twice")
        _FACTS[name] = function
        return function

    return register


def known_facts() -> frozenset[str]:
    return frozenset(_FACTS)


def referenced(expressions: Iterable[str]) -> set[str]:
    """The fact names a set of expressions read."""
    return {name for e in expressions for name in _REFERENCE.findall(e)}


def compute(conn: Any, names: Iterable[str], args: Mapping[str, Any]) -> dict[str, Any]:
    """The named facts for this call. One that is unknown or raises is left out,
    so the condition reading it fails."""
    values: dict[str, Any] = {}
    for name in names:
        function = _FACTS.get(name)
        if function is None:
            continue
        try:
            # A savepoint, so a fact's failed query cannot abort the gate's
            # transaction — and with it the action the gate is checking.
            with conn.transaction():
                values[name] = function(conn, args)
        except Exception:  # noqa: BLE001 — a failing fact is an absent fact
            log.exception("fact %s failed — the condition reading it fails", name)
    return values
