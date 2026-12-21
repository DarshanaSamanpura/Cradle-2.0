"""The paging contract (CRADLE-DECISIONS.md #78): bounds, cursors, and pages that
neither repeat nor skip a row when rows change between requests."""

from __future__ import annotations

from typing import Any

import pytest

from agent.paging import (
    MAX_LIMIT,
    PageRequest,
    after,
    decode_cursor,
    encode_cursor,
    every,
    page_list,
    page_of,
)
from agent.services.errors import Invalid


@pytest.mark.parametrize("limit", [0, -1, MAX_LIMIT + 1])
def test_a_limit_out_of_bounds_is_refused(limit: int) -> None:
    with pytest.raises(Invalid):
        PageRequest(limit=limit)


def test_a_cursor_round_trips_its_key() -> None:
    cursor = encode_cursor(["ann@example.com", "", "6f1c"])
    assert "=" not in cursor
    assert decode_cursor(cursor, 3) == ["ann@example.com", "", "6f1c"]


@pytest.mark.parametrize("cursor", ["", "!!!", "bm90IGpzb24", encode_cursor(["a"])])
def test_a_cursor_this_list_did_not_give_out_is_refused(cursor: str) -> None:
    with pytest.raises(Invalid, match="not one this list gave out"):
        decode_cursor(cursor, 2)


def test_after_is_true_on_the_first_page_and_parameterised_after() -> None:
    columns = [("lower(email)", "text"), ("id", "uuid")]
    assert after(columns, PageRequest()) == ("TRUE", [])
    sql, values = after(columns, PageRequest(cursor=encode_cursor(["b", "id-1"])))
    assert sql == "(lower(email), id) > (%s::text, %s::uuid)"
    assert values == ["b", "id-1"]


def _rows(n: int) -> list[dict[str, Any]]:
    return [{"name": f"p{i:03d}", "id": str(i)} for i in range(n)]


def _key(row: Any) -> list[Any]:
    return [row["name"], row["id"]]


def test_page_of_says_whether_another_page_follows() -> None:
    rows = _rows(4)
    first = page_of(rows[:4], PageRequest(limit=3), _key, dict)
    assert [r["name"] for r in first["items"]] == ["p000", "p001", "p002"]
    assert decode_cursor(first["next_cursor"], 2) == ["p002", "2"]
    last = page_of(rows[3:4], PageRequest(limit=3), _key, dict)
    assert last["next_cursor"] is None
    assert page_of([], PageRequest(), _key, dict) == {"items": [], "next_cursor": None}


def test_page_list_walks_every_row_once_while_rows_are_added() -> None:
    rows = _rows(120)
    seen: list[str] = []
    page = PageRequest(limit=50)
    while True:
        got = page_list(rows, page, _key)
        seen += [r["name"] for r in got["items"]]
        if got["next_cursor"] is None:
            break
        rows = sorted([*rows, {"name": "p000a", "id": "x"}], key=_key)  # added behind
        page = PageRequest(limit=50, cursor=got["next_cursor"])
    assert seen == [r["name"] for r in _rows(120)]


def test_ties_on_a_name_are_broken_by_id() -> None:
    rows = [{"name": "same", "id": str(i)} for i in range(5)]
    first = page_list(rows, PageRequest(limit=2), _key)
    second = page_list(rows, PageRequest(limit=2, cursor=first["next_cursor"]), _key)
    assert [r["id"] for r in first["items"] + second["items"]] == ["0", "1", "2", "3"]


def test_every_walks_all_pages_for_a_script() -> None:
    rows = _rows(450)
    assert [r["id"] for r in every(lambda page: page_list(rows, page, _key))] == [
        r["id"] for r in rows]
