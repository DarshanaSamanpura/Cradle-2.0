"""Tests for agent/authz/permissions.py — the pure composition rules."""

from __future__ import annotations

import pytest

from agent.authz.permissions import (
    Permissions,
    Predicate,
    RestrictionError,
    RowFilter,
    combine_row_filters,
    compile_filter,
    compose_denied_columns,
    project,
    tighten,
)

# ── Predicate validation ────────────────────────────────────────────


def test_a_plain_predicate_is_accepted() -> None:
    p = Predicate(field="department", op="eq", value="finance")
    assert p.to_sql() == ('"department" = %s', ["finance"])


@pytest.mark.parametrize(
    "field",
    ["department; DROP TABLE users", "1department", "Department", "dept name",
     "dept'", "*", ""],
)
def test_predicate_fields_must_be_plain_identifiers(field: str) -> None:
    """The field is interpolated into SQL, because a placeholder cannot stand in
    for an identifier — so it is the one place injection could enter."""
    with pytest.raises(RestrictionError, match="not a plain column name"):
        Predicate(field=field, op="eq", value="x")


def test_unknown_operators_are_rejected() -> None:
    """Enumerated rather than open. An open operator set means accepting a SQL
    fragment out of a database column."""
    with pytest.raises(RestrictionError, match="unknown predicate operator"):
        Predicate(field="department", op="regex", value=".*")


def test_list_operators_need_a_list() -> None:
    with pytest.raises(RestrictionError, match="needs a list value"):
        Predicate(field="department", op="in", value="finance")


def test_list_operator_compiles_to_a_single_parameter() -> None:
    sql, params = Predicate(field="id", op="in", value=["a", "b"]).to_sql()
    assert sql == '"id" = ANY(%s)'
    assert params == [["a", "b"]]


def test_null_operators_take_no_parameter() -> None:
    assert Predicate(field="deleted_at", op="is_null").to_sql() == ('"deleted_at" IS NULL', [])


def test_from_json_rejects_a_sql_string() -> None:
    """The shape the constrained form exists to prevent."""
    with pytest.raises(RestrictionError, match="must be an object"):
        Predicate.from_json("department = 'finance'")


def test_from_json_requires_field_and_op() -> None:
    with pytest.raises(RestrictionError, match="missing op"):
        Predicate.from_json({"field": "department"})


# ── Column composition ──────────────────────────────────────────────


def test_no_contributing_groups_denies_nothing() -> None:
    assert compose_denied_columns([]) == frozenset()


def test_a_single_group_restriction_applies() -> None:
    assert compose_denied_columns([frozenset({"salary"})]) == frozenset({"salary"})


def test_only_columns_every_group_denies_are_denied() -> None:
    """Least restrictive across groups."""
    assert compose_denied_columns(
        [frozenset({"salary", "ssn"}), frozenset({"salary"})]
    ) == frozenset({"salary"})


def test_one_unrestricted_group_removes_the_restriction() -> None:
    """The case the composition rule exists for, and the one most likely to
    surprise: a user in a restricted group and an unrestricted one sees the
    column, because adding a group must never take access away."""
    assert compose_denied_columns([frozenset({"salary"}), frozenset()]) == frozenset()


def test_principal_scope_only_tightens() -> None:
    assert tighten(frozenset({"salary"}), frozenset({"ssn"})) == frozenset({"salary", "ssn"})


def test_principal_scope_cannot_loosen() -> None:
    """There is no argument that removes a group's restriction — widening is
    done by changing a group, so access widens in exactly one place."""
    assert tighten(frozenset({"salary"}), frozenset()) == frozenset({"salary"})


# ── Row composition ─────────────────────────────────────────────────

FINANCE = (Predicate(field="department", op="eq", value="finance"),)
OWN = (Predicate(field="owner_id", op="eq", value="u1"),)


def test_nothing_restricted_is_no_filter() -> None:
    """None rather than an empty filter, so 'unfiltered' and 'a filter matching
    everything' cannot be confused."""
    assert combine_row_filters([], ()) is None


def test_one_unrestricted_group_removes_the_row_filter() -> None:
    assert combine_row_filters([FINANCE, ()], ()) is None


def test_two_restricted_groups_compose_with_or() -> None:
    engineering = (Predicate(field="department", op="eq", value="engineering"),)
    result = combine_row_filters([FINANCE, engineering], ())
    assert result is not None
    assert result.alternatives == (FINANCE, engineering)


def test_principal_predicates_are_required_even_with_no_group_filter() -> None:
    """What makes 'this principal sees only their own records' expressible."""
    result = combine_row_filters([()], OWN)
    assert result is not None
    assert result.alternatives == ()
    assert result.required == OWN


# ── Compilation ─────────────────────────────────────────────────────


def test_no_filter_compiles_to_nothing() -> None:
    assert compile_filter(None) == ("", [])


def test_alternatives_compile_to_or() -> None:
    engineering = (Predicate(field="department", op="eq", value="engineering"),)
    sql, params = compile_filter(RowFilter(alternatives=(FINANCE, engineering)))
    assert sql == '(("department" = %s) OR ("department" = %s))'
    assert params == ["finance", "engineering"]


def test_required_predicates_are_anded_on_top() -> None:
    sql, params = compile_filter(RowFilter(alternatives=(FINANCE,), required=OWN))
    assert sql == '(("department" = %s)) AND ("owner_id" = %s)'
    assert params == ["finance", "u1"]


def test_every_value_is_a_parameter() -> None:
    """Only the column name is interpolated; a value never reaches the SQL."""
    sql, params = compile_filter(
        RowFilter(required=(Predicate(field="name", op="eq", value="'; DROP TABLE users--"),))
    )
    assert "DROP TABLE" not in sql
    assert params == ["'; DROP TABLE users--"]


# ── Projection ──────────────────────────────────────────────────────


def test_denied_columns_are_stripped() -> None:
    perms = Permissions(denied_columns={"example_employee": frozenset({"salary"})})
    rows = [{"id": "e1", "name": "Ada", "salary": 120_000}]
    assert project(rows, "example_employee", perms) == [{"id": "e1", "name": "Ada"}]


def test_projection_leaves_other_resources_alone() -> None:
    perms = Permissions(denied_columns={"example_invoice": frozenset({"amount"})})
    rows = [{"id": "e1", "salary": 1}]
    assert project(rows, "example_employee", perms) == rows


def test_projection_copies_rather_than_mutating() -> None:
    """The caller may be holding rows from a cache."""
    perms = Permissions(denied_columns={"example_employee": frozenset({"salary"})})
    original = {"id": "e1", "salary": 1}
    project([original], "example_employee", perms)
    assert "salary" in original
