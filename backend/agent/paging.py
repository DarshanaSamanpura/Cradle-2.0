"""Paged lists — one contract for every list Cradle returns (CRADLE-DECISIONS.md #78).

A list takes a ``PageRequest`` — ``limit`` (1 to ``MAX_LIMIT``, default
``DEFAULT_LIMIT``) and ``cursor`` (opaque, from the previous page) — and returns
``{"items": [...], "next_cursor": str | None}``; ``None`` means there is no more.

**Keyset, not offset.** A cursor carries the sort key of the last row returned,
so the next page starts strictly after it: rows added or removed meanwhile never
make a page repeat or skip one. The sort key must be unique — end it with the id —
ascending in every column, and never NULL (``COALESCE`` it). Row restrictions
apply in the query before paging, so a page never reveals how many rows are hidden.

A cursor is opaque to clients but not secret: it holds sort values the caller
has already seen. A malformed one is refused with ``Invalid`` (422), never
treated as the first page.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from agent.services.errors import Invalid

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
_VERSION = "c1"

Page = dict[str, Any]


@dataclass(frozen=True)
class PageRequest:
    """Which page of a list to return."""

    limit: int = DEFAULT_LIMIT
    cursor: str | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.limit <= MAX_LIMIT:
            raise Invalid(f"limit must be between 1 and {MAX_LIMIT}")


def encode_cursor(key: Sequence[Any]) -> str:
    """The cursor for a row whose sort key is ``key``."""
    raw = json.dumps([_VERSION, list(key)], default=str, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str, width: int) -> list[Any]:
    """The sort key a cursor carries, ``width`` values long; ``Invalid`` otherwise."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        version, key = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except (ValueError, TypeError, binascii.Error):
        raise Invalid("this cursor is not one this list gave out") from None
    if version != _VERSION or not isinstance(key, list) or len(key) != width:
        raise Invalid("this cursor is not one this list gave out")
    return key


def after(columns: Sequence[tuple[str, str]], page: PageRequest) -> tuple[str, list[Any]]:
    """A SQL condition for "after the cursor" over ``columns`` — each a
    ``(sql_expression, postgres_type)`` pair in sort order — and its parameters.
    ``TRUE`` on the first page. The expressions are the caller's own SQL, never
    client input; the cursor's values are always parameters."""
    if page.cursor is None:
        return "TRUE", []
    values = decode_cursor(page.cursor, len(columns))
    left = ", ".join(expr for expr, _ in columns)
    right = ", ".join(f"%s::{kind}" for _, kind in columns)
    return f"({left}) > ({right})", values


def sort_keys(columns: Sequence[tuple[str, str]]) -> str:
    """Select-list entries carrying each sort column as ``_k0``, ``_k1``…, so a
    row's cursor is exactly the values the query compared (``row_key``)."""
    return "".join(f", {expr} AS _k{i}" for i, (expr, _) in enumerate(columns))


def row_key(row: Mapping[str, Any]) -> list[Any]:
    """The sort key ``sort_keys`` selected into ``row``."""
    return [value for name, value in row.items() if name.startswith("_k")]


def tail(columns: Sequence[tuple[str, str]], page: PageRequest) -> tuple[str, list[Any]]:
    """`` AND <after the cursor> ORDER BY <columns> LIMIT <limit + 1>``, and its
    parameters, to end a query whose ``WHERE`` is already written."""
    condition, values = after(columns, page)
    order = ", ".join(expr for expr, _ in columns)
    return f" AND {condition} ORDER BY {order} LIMIT %s", [*values, page.limit + 1]


def page_of[R](rows: Sequence[R], page: PageRequest, key: Callable[[R], Sequence[Any]],
               shape: Callable[[R], Any]) -> Page:
    """A page from rows fetched with ``LIMIT page.limit + 1``: the extra row,
    if there is one, only says that another page follows."""
    shown = list(rows[: page.limit])
    more = len(rows) > page.limit and bool(shown)
    return {"items": [shape(r) for r in shown],
            "next_cursor": encode_cursor(key(shown[-1])) if more else None}


def page_list(items: Sequence[Mapping[str, Any]], page: PageRequest,
              key: Callable[[Mapping[str, Any]], Sequence[Any]]) -> Page:
    """A page of a list built in Python, ``items`` already sorted by ``key``,
    whose values must survive JSON unchanged (strings, numbers)."""
    rest: Sequence[Mapping[str, Any]] = items
    if page.cursor is not None:
        last = decode_cursor(page.cursor, len(key(items[0])) if items else 0)
        rest = [item for item in items if list(key(item)) > last]
    return page_of(rest[: page.limit + 1], page, key, dict)


def every(fetch: Callable[[PageRequest], Page]) -> Iterator[Any]:
    """Every item of a paged list, page after page — for scripts that need the whole
    list, never for a request: a screen pages."""
    page = PageRequest(limit=MAX_LIMIT)
    while True:
        got = fetch(page)
        yield from got["items"]
        if got["next_cursor"] is None:
            return
        page = PageRequest(limit=MAX_LIMIT, cursor=got["next_cursor"])
