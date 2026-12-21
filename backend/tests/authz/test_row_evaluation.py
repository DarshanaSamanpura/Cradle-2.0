"""Row filters evaluated in Python must never admit what the same filter in SQL
excludes — and should agree exactly wherever the types are unambiguous.

An event body is judged by ``RowFilter.admits``; a table by ``compile_filter``.
Python judges the row **as it appears in an event body** — money as a string,
timestamps as UTC ISO strings — because that is what delivery actually sees. SQL
judges the typed original. Tested against real PostgreSQL rather than asserted
from reading the code, because the gap between the two is exactly where a leak
would live.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

from agent.authz import row_match
from agent.authz.permissions import (
    DENY_ALL,
    Predicate,
    RestrictionError,
    RowFilter,
    compile_filter,
)
from agent.db import DbConn
from agent.events.body import to_body

IST = timezone(timedelta(hours=5, minutes=30))

TYPED: list[dict[str, Any]] = [
    {"id": 1, "department": "finance", "level": 3, "salary": Decimal("95000.00"),
     "at": datetime(2026, 9, 29, 10, 0, tzinfo=IST)},          # 04:30 UTC
    {"id": 2, "department": "engineering", "level": 5, "salary": Decimal("120000.50"),
     "at": datetime(2026, 9, 29, 6, 0, tzinfo=UTC)},
    {"id": 3, "department": None, "level": 1, "salary": None, "at": None},
    {"id": 4, "department": "finance", "level": None, "salary": Decimal("95000"),
     "at": datetime(2026, 9, 29, 5, 0, tzinfo=UTC)},
    {"id": 5, "department": "hr", "level": 7, "salary": Decimal("9.5"),
     "at": datetime(2025, 1, 1, tzinfo=UTC)},
]
BODIES: list[dict[str, Any]] = [to_body(row) for row in TYPED]

NOON_UTC = "2026-09-29T05:00:00+00:00"

# Filters where the body's types are unambiguous: Python must agree exactly.
EXACT = [
    Predicate("department", "eq", "finance"),
    Predicate("department", "ne", "finance"),
    Predicate("level", "lt", 5),
    Predicate("level", "lte", 5),
    Predicate("level", "gt", 3),
    Predicate("level", "gte", 3),
    Predicate("department", "in", ["finance", "hr"]),
    Predicate("department", "in", []),
    Predicate("department", "not_in", ["finance"]),
    Predicate("department", "not_in", ["finance", None]),
    Predicate("department", "not_in", []),
    Predicate("department", "is_null"),
    Predicate("department", "is_not_null"),
    Predicate("level", "eq", None),
    # Money: a string in the body, a number in the predicate — read as numbers.
    Predicate("salary", "eq", 95000),
    Predicate("salary", "ne", 95000),
    Predicate("salary", "lt", 100000),
    Predicate("salary", "gte", Decimal("95000.00")),
    Predicate("salary", "in", [95000, 120000]),
    Predicate("salary", "not_in", [95000]),
    # Time: UTC in the body, UTC in the predicate — text and time readings agree.
    Predicate("at", "lt", NOON_UTC),
    Predicate("at", "gte", NOON_UTC),
    Predicate("at", "eq", NOON_UTC),
    Predicate("at", "ne", NOON_UTC),
]

# Filters Python cannot read unambiguously. It may deny more than SQL — never admit more.
AMBIGUOUS = [
    Predicate("salary", "ne", "95000"),             # text says different, numbers say equal
    Predicate("salary", "eq", "95000"),
    Predicate("at", "lt", "2026-09-29T10:30:00+05:30"),  # a non-UTC predicate
    Predicate("at", "ne", "2026-09-29T10:30:00+05:30"),
    Predicate("department", "eq", 1),                # text column, number predicate
]

FILTERS = [
    *(RowFilter(required=(p,)) for p in EXACT),
    RowFilter(alternatives=((EXACT[0],), (EXACT[4],))),
    RowFilter(alternatives=((EXACT[0], EXACT[2]),), required=(EXACT[12],)),
    RowFilter(alternatives=((EXACT[1],), (EXACT[11],)), required=(EXACT[3],)),
    RowFilter(alternatives=((EXACT[14],), (EXACT[20],))),
]


@pytest.fixture
def table(db_conn: DbConn) -> DbConn:
    with db_conn.cursor() as cur:
        cur.execute(
            "CREATE TEMP TABLE rows_under_test "
            "(id int, department text, level int, salary numeric, at timestamptz)"
        )
        for row in TYPED:
            cur.execute(
                "INSERT INTO rows_under_test VALUES "
                "(%(id)s, %(department)s, %(level)s, %(salary)s, %(at)s)", row,
            )
    return db_conn


def _sql_ids(conn: DbConn, row_filter: RowFilter) -> set[int]:
    where, params = compile_filter(row_filter)
    with conn.cursor() as cur:
        try:
            cur.execute(f"SELECT id FROM rows_under_test WHERE {where}", params)  # noqa: S608
        except Exception:  # noqa: BLE001 — SQL refused the comparison: nothing is visible
            conn.rollback()
            return set()
        return {r["id"] for r in cur.fetchall()}


def _python_ids(row_filter: RowFilter) -> set[int]:
    return {body["id"] for body in BODIES if row_filter.admits(body)}


@pytest.mark.parametrize("row_filter", FILTERS, ids=lambda f: repr(f)[:90])
def test_python_and_sql_admit_the_same_rows(table: DbConn, row_filter: RowFilter) -> None:
    assert _python_ids(row_filter) == _sql_ids(table, row_filter)


@pytest.mark.parametrize("predicate", AMBIGUOUS, ids=repr)
def test_ambiguity_never_admits_more_than_sql(table: DbConn, predicate: Predicate) -> None:
    row_filter = RowFilter(required=(predicate,))
    assert _python_ids(row_filter) <= _sql_ids(table, row_filter)


# ── The cases that motivated row_match ──────────────────────────────


@pytest.mark.parametrize(
    ("op", "value", "expected"),
    [
        ("ne", 95000, False),        # leaked before: "95000.00" != 95000 in Python
        ("not_in", [95000], False),  # leaked before, for the same reason
        ("eq", 95000, True),         # was over-strict
        ("lt", 100000, True),        # was over-strict
    ],
)
def test_money_in_a_body_compares_as_a_number(op: str, value: Any, expected: bool) -> None:
    assert Predicate("salary", op, value).matches({"salary": "95000.00"}) is expected


def test_eq_and_ne_both_deny_when_the_readings_disagree() -> None:
    """Not negations of each other under ambiguity — a missed delivery, never a leak."""
    body = {"salary": "95000.00"}
    assert not Predicate("salary", "eq", "95000").matches(body)
    assert not Predicate("salary", "ne", "95000").matches(body)


def test_a_mixed_type_list_is_refused_when_the_predicate_is_made() -> None:
    """The driver cannot bind it, so the SQL would never run. Refused up front,
    it becomes deny-all in both places rather than admitting in Python alone."""
    with pytest.raises(RestrictionError, match="one type"):
        Predicate("salary", "in", [95000, 9.5])


def test_a_bool_is_not_a_number() -> None:
    assert row_match.readings(True, 1) == []
    assert not Predicate("flag", "eq", 1).matches({"flag": True})
    assert Predicate("flag", "eq", True).matches({"flag": True})


def test_values_that_cannot_be_compared_match_nothing() -> None:
    assert not Predicate("level", "gt", 3).matches({"level": "high"})
    assert not Predicate("level", "gt", 3).matches({"level": [3]})


def test_a_naive_timestamp_is_not_read_as_an_instant() -> None:
    assert row_match.readings("2026-09-29T05:00:00", "2026-09-29T05:00:00+00:00") == [
        ("2026-09-29T05:00:00", "2026-09-29T05:00:00+00:00"),
    ]


def test_bodies_carry_timestamps_in_utc() -> None:
    assert BODIES[0]["at"] == "2026-09-29T04:30:00+00:00"


# ── Fail-closed basics ──────────────────────────────────────────────


def test_a_field_the_row_does_not_have_matches_nothing() -> None:
    """SQL would error on an unknown column; Python fails closed instead."""
    for op, value in (("eq", 1), ("is_null", None), ("not_in", [])):
        assert not Predicate("missing", op, value).matches({"id": 1})


def test_the_deny_all_sentinel_denies_every_row() -> None:
    assert not any(RowFilter(required=(DENY_ALL,)).admits(row) for row in BODIES)


def test_no_restrictions_admits_everything() -> None:
    assert all(RowFilter().admits(row) for row in BODIES)
