"""Case records — how a case's history is checked against a row filter.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §9 and CRADLE-DECISIONS.md #33.

A case's history (the journal, its inbox items, its refusals) holds ids, not
the record's data — so a row filter like "only Kandy's invoices" cannot be
judged from the history alone. A project declares how to load the record a
case is about, like a fact or a pile:

    @case_record("invoice")
    def invoice(conn, invoice_id) -> Mapping[str, Any] | None:
        ...  # read-only: the row's fields, or None if there is no such record

and a person whose permissions filter that resource's rows sees the case only if
its record passes their filter. Without a loader, a row-filtered person is
refused the case: fail closed, never shown by default.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any

RecordLoader = Callable[[Any, str], Mapping[str, Any] | None]

_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_LOADERS: dict[str, RecordLoader] = {}


def case_record(resource: str) -> Callable[[RecordLoader], RecordLoader]:
    """Declare how to load the record behind a ``<resource>:<id>`` case."""
    if not _NAME.match(resource):
        raise ValueError(f"case record resource {resource!r} must be lowercase snake_case")

    def register(loader: RecordLoader) -> RecordLoader:
        existing = _LOADERS.get(resource)
        if existing is not None and existing is not loader:
            raise ValueError(f"case record for {resource!r} is declared twice")
        _LOADERS[resource] = loader
        return loader

    return register


def loader_for(resource: str) -> RecordLoader | None:
    return _LOADERS.get(resource)
