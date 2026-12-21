"""Turning a capability's return value into an event body.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Data in the body, enforced at
delivery").

The body is the return value as the caller saw it, converted to plain JSON types
once, at emission. Converting early rather than serializing the object later
means every subscriber — and the delivery step that projects the body for each
of them — works on dicts and lists, never on a domain object whose attributes
might be computed, lazy, or bound to a closed connection.

The contract, so a service author knows what survives the trip:

* ``None``, ``bool``, ``int``, ``float``, ``str`` — unchanged.
* ``Decimal`` — a **string**, never a float: a float would silently change a
  monetary amount, and an event that misreports money is worse than none.
* ``datetime``, ``date``, ``time`` — ISO 8601 strings, timezone-aware
  datetimes normalized to UTC. ``UUID`` — a string.
  ``Enum`` — its value.
* Mappings with string keys, lists, tuples, sets — recursively, sets sorted
  where their items allow it so the same value always serializes the same way.
* Dataclasses and Pydantic models — as their fields, recursively.

Anything else raises ``BodyError``. Emission catches it, emits an empty body and
logs — a return value that cannot be published must never fail the call.
"""

from __future__ import annotations

import dataclasses
import enum
import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

_MAX_DEPTH = 32


class BodyError(TypeError):
    """A return value that has no JSON form under the contract above."""


def to_body(value: Any) -> Any:
    """``value`` as JSON-compatible data. Raises ``BodyError`` otherwise."""
    return _convert(value, 0)


def _convert(value: Any, depth: int) -> Any:
    if depth > _MAX_DEPTH:
        raise BodyError(f"return value nested deeper than {_MAX_DEPTH} levels")
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    scalar = _scalar(value)
    if scalar is not None:
        return scalar
    if isinstance(value, Mapping):
        return _mapping(value, depth)
    if isinstance(value, (list, tuple)):
        return [_convert(v, depth + 1) for v in value]
    if isinstance(value, (set, frozenset)):
        return _sorted_if_possible([_convert(v, depth + 1) for v in value])
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        fields = {f.name: getattr(value, f.name) for f in dataclasses.fields(value)}
        return _mapping(fields, depth)
    dump = getattr(value, "model_dump", None)
    if callable(dump):  # Pydantic v2 — python mode, so its fields follow the rules above
        return _convert(dump(), depth + 1)
    raise BodyError(f"cannot publish a {type(value).__name__} in an event body")


def _scalar(value: Any) -> str | int | float | None:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime) and value.tzinfo is not None:
        # One offset for every instant, so row filters on a timestamp read the
        # same whether judged as text or as time — see agent/authz/row_match.py.
        return value.astimezone(UTC).isoformat()
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, enum.Enum):
        return value.value if isinstance(value.value, (str, int, float)) else value.name
    return None


def _mapping(value: Mapping[Any, Any], depth: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise BodyError(f"mapping key {key!r} is not a string")
        out[key] = _convert(item, depth + 1)
    return out


def _sorted_if_possible(items: list[Any]) -> list[Any]:
    try:
        return sorted(items)
    except TypeError:
        return items
