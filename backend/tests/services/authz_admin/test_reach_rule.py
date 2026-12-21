"""Tests for services/authz_admin/_reach.py — the escalation rule, pure."""

from __future__ import annotations

from agent.authz.permissions import Permissions, Predicate, RowFilter
from agent.services.authz_admin._reach import GroupGrant, shortfall, unrestricted_on

FINANCE = Predicate("department", "eq", "finance")
SENIOR = Predicate("level", "gte", 5)


def _holder(*caps: str, denied: set[str] | None = None, rows: RowFilter | None = None,
            ) -> Permissions:
    return Permissions(
        capabilities=frozenset(caps),
        denied_columns={"example_employee": frozenset(denied)} if denied else {},
        row_filters={"example_employee": rows} if rows else {},
    )


def test_a_group_granting_only_what_you_hold_is_within_reach() -> None:
    assert shortfall(_holder("example_employee:read", "example_employee:update"),
                     GroupGrant(frozenset({"example_employee:read"}))) == []


def test_an_unheld_capability_puts_it_out_of_reach() -> None:
    [reason] = shortfall(_holder("example_employee:read"),
                         GroupGrant(frozenset({"example_employee:read", "example_employee:archive"})))
    assert "example_employee:archive" in reason


def test_an_unrestricted_group_is_out_of_reach_for_a_restricted_holder() -> None:
    """The restriction half: joining it would show salary without a new capability."""
    [reason] = shortfall(_holder("example_employee:read", denied={"salary"}),
                         GroupGrant(frozenset({"example_employee:read"})))
    assert reason == "it shows example_employee columns hidden from you: salary"


def test_a_group_hiding_at_least_as_much_is_within_reach() -> None:
    group = GroupGrant(frozenset({"example_employee:read"}),
                       denied={"example_employee": frozenset({"salary", "bonus"})})
    assert shortfall(_holder("example_employee:read", denied={"salary"}), group) == []


def test_restrictions_only_matter_for_resources_the_group_grants() -> None:
    assert shortfall(_holder("example_employee:read", "example_report:build", denied={"salary"}),
                     GroupGrant(frozenset({"example_report:build"}))) == []


def test_a_group_filtering_rows_less_strictly_is_out_of_reach() -> None:
    holder = _holder("example_employee:read", rows=RowFilter(required=(FINANCE,)))
    [reason] = shortfall(holder, GroupGrant(frozenset({"example_employee:read"})))
    assert reason == "it filters example_employee rows less strictly than you are filtered"


def test_a_group_carrying_your_row_predicates_is_within_reach() -> None:
    holder = _holder("example_employee:read", rows=RowFilter(required=(FINANCE,)))
    group = GroupGrant(frozenset({"example_employee:read"}), predicates={"example_employee": (FINANCE, SENIOR)})
    assert shortfall(holder, group) == []


def test_one_alternative_is_enough_when_you_have_several() -> None:
    holder = _holder("example_employee:read",
                     rows=RowFilter(alternatives=((FINANCE,), (SENIOR,))))
    within = GroupGrant(frozenset({"example_employee:read"}), predicates={"example_employee": (SENIOR,)})
    beyond = GroupGrant(frozenset({"example_employee:read"}),
                        predicates={"example_employee": (Predicate("level", "gte", 1),)})
    assert shortfall(holder, within) == []
    assert shortfall(holder, beyond) != []


def test_an_equivalent_but_differently_written_predicate_is_refused() -> None:
    """Syntactic, and conservative: a rephrasing, never an escalation."""
    holder = _holder("example_employee:read", rows=RowFilter(required=(FINANCE,)))
    group = GroupGrant(frozenset({"example_employee:read"}),
                       predicates={"example_employee": (Predicate("department", "in", ["finance"]),)})
    assert shortfall(holder, group) != []


def test_every_reason_is_reported() -> None:
    holder = _holder("example_employee:read", denied={"salary"}, rows=RowFilter(required=(FINANCE,)))
    assert len(shortfall(holder, GroupGrant(frozenset({"example_employee:read", "x:y"})))) == 3


def test_unrestricted_on() -> None:
    assert unrestricted_on(_holder("example_employee:read"), "example_employee")
    assert not unrestricted_on(_holder(denied={"salary"}), "example_employee")
    assert not unrestricted_on(_holder(rows=RowFilter(required=(FINANCE,))), "example_employee")
