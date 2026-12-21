"""What the person asking may not see, told to the Screen Assistant on every turn.

DERIVED FROM CRADLE-DECISIONS.md #105 (the developer, 2026-10-20: a "not permitted"
answer must be meaningful). Since #104 the assistant reads only what the person may,
so a lookup quietly returns less — and "none in Jaffna" would read as a fact when it
means "you cannot see Jaffna". Generated from the same intersected permissions the
gate checks, like an agent's authority (#86): the form's lookups this person may not
use, the records they are limited to, the fields hidden from them. Rules and names
only — never a hidden value. Pure: nothing here reads the database.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from agent.authz.capabilities import capability_of
from agent.authz.permissions import Permissions, Predicate, RowFilter

NOTHING = "Nothing in the lookups you have here is hidden from this person."
NO_LOOKUPS = ("You look nothing up on this screen. A screen or task that is not in their "
              "menu is one they may not use.")

_OPS = {"eq": "is", "ne": "is not", "lt": "is below", "lte": "is at most",
        "gt": "is above", "gte": "is at least"}


def _words(resource: str) -> str:
    return resource.removeprefix("example_").replace("_", " ")


def _value(value: Any) -> str:
    return ", ".join(map(str, value)) if isinstance(value, (list, tuple)) else str(value)


def _predicate(p: Predicate) -> str:
    field = p.field.replace("_", " ")
    if p.op in _OPS:
        return f"{field} {_OPS[p.op]} {_value(p.value)}"
    if p.op == "in":
        return f"{field} is one of {_value(p.value)}"
    if p.op == "not_in":
        return f"{field} is none of {_value(p.value)}"
    return f"{field} is {'empty' if p.op == 'is_null' else 'set'}"


def _all(predicates: Iterable[Predicate]) -> str:
    return " and ".join(_predicate(p) for p in predicates)


def describe_rows(row_filter: RowFilter) -> str:
    """A row filter as a sentence: "garage is colombo and status is open"."""
    parts = []
    if row_filter.alternatives:
        either = [_all(c) for c in row_filter.alternatives]
        parts.append(either[0] if len(either) == 1
                     else "either " + " or ".join(f"({e})" for e in either))
    if row_filter.required:
        parts.append(_all(row_filter.required))
    return " and ".join(parts)


def describe_access(permissions: Permissions | None, form_tools: Sequence[str],
                    tools: Sequence[Any]) -> str:
    """What this person may not see here: ``form_tools`` the open form's lookups,
    ``tools`` the project tools (to name and place them). ``NOTHING`` when nothing."""
    if permissions is None:
        return "This person's access could not be read: look nothing up for them."
    if not form_tools:
        return NO_LOOKUPS
    by_name = {t.name: t for t in tools}
    lines: list[str] = []
    resources: set[str] = set()
    for name in form_tools:
        tool = by_name.get(name)
        spec = capability_of(tool.handler) if tool is not None else None
        if tool is None or spec is None:
            continue
        if not permissions.allows(spec.key):
            lines.append(f"- {name} ({_first_sentence(tool.description)}): not available "
                         "to this person, so you cannot use it for them.")
        else:
            resources.add(spec.key.split(":", 1)[0])
    for resource in sorted(resources):
        if (rows := permissions.filter_for(resource)) is not None:
            lines.append(f"- {_words(resource)}: they see only records where "
                         f"{describe_rows(rows)} — your lookups return only those.")
        if columns := permissions.denied_for(resource):
            lines.append(f"- {_words(resource)}: {', '.join(sorted(columns))} "
                         f"{'is' if len(columns) == 1 else 'are'} hidden from them — "
                         "never in what you look up.")
    return "\n".join(lines) if lines else NOTHING


def _first_sentence(text: str) -> str:
    text = " ".join(text.split()).rstrip(".")
    end = text.find(". ")
    return text if end < 0 else text[:end]
