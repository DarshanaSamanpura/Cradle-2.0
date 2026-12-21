"""Tests for agent/authz/conditions.py — pure, no database.

The property that matters most is that the gate fails closed: anything other
than a clean ``true`` holds nothing.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from agent.authz.conditions import InvalidCondition, cel_value, holds, validate

LIMIT = "args.total <= 25000 && week.prepared_total + args.total <= 50000"


def _week(total: float) -> dict[str, dict[str, float]]:
    return {"week": {"prepared_total": total}}


@pytest.mark.parametrize(("total", "week", "expected"), [
    (20000, 10000, True),
    (25000, 25000, True),      # both boundaries are inclusive
    (25000.01, 0, False),
    (40000, 0, False),
    (30000, 30000, False),
    (Decimal("19999.99"), 0, True),
])
def test_the_worked_example_limit(total: float, week: float, expected: bool) -> None:
    assert holds(LIMIT, {"total": total}, _week(week)) is expected


@pytest.mark.parametrize(("expression", "args"), [
    ("args.totl <= 25000", {"total": 1}),            # a key the call does not have
    ("args.total <= 25000", {}),                     # an argument missing entirely
    ("int(args.total) / 0 > 1", {"total": 1}),          # integer division by zero
    ("args.total + 1", {"total": 1}),                # not a yes-or-no answer
    ("args.lines.all(a, args.lines.all(b, a >= 0.0))", {"lines": list(range(5000))}),
    ("this is not cel", {"total": 1}),
])
def test_anything_but_a_clean_true_holds_nothing(expression: str, args: dict) -> None:
    assert holds(expression, args, _week(0)) is False


def test_strings_and_lists_work_for_pre_authorization_style_limits() -> None:
    assert holds("args.supplier in ['acme', 'globex']", {"supplier": "acme"}, {})
    assert not holds("args.supplier in ['acme', 'globex']", {"supplier": "evil"}, {})


def test_cel_value_normalizes_numbers_and_keeps_booleans() -> None:
    assert cel_value({"a": 1, "b": Decimal("2.5"), "c": True, "d": [1, "x"], "e": None,
                      "f": object}) == {"a": 1.0, "b": 2.5, "c": True, "d": [1.0, "x"],
                                        "e": None, "f": str(object)}


# ── Validation when a condition is written ──────────────────────────


def test_a_valid_condition_comes_back_stripped() -> None:
    assert validate(f"  {LIMIT}  ", ["total"], ["prepared_total"]) == LIMIT


@pytest.mark.parametrize(("expression", "reason"), [
    ("", "empty"),
    ("args.total <= ", "Syntax error"),
    ("argz.total <= 1", "undeclared"),
    ("args.total + 1", "yes-or-no"),
    ("args.totl <= 25000", "only the capability's arguments"),
    ("week.prepared_totl <= 50000", "ledger metrics"),
])
def test_an_unusable_condition_is_refused_when_written(expression: str, reason: str) -> None:
    with pytest.raises(InvalidCondition, match=reason):
        validate(expression, ["total"], ["prepared_total"])
