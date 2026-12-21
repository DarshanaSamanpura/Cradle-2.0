"""An agent acting for a person may do only what both may (CRADLE-DECISIONS.md #104)."""

from __future__ import annotations

import pytest

from agent.authz import Principal
from agent.authz.decisions import NotPermitted, authorize
from agent.authz.permissions import (
    Budget,
    Condition,
    Permissions,
    Predicate,
    RowFilter,
    compile_filter,
    intersect,
)

COLOMBO = Predicate("garage", "eq", "colombo")
JAFFNA = Predicate("garage", "eq", "jaffna")
IN_STOCK = Predicate("qty", "gt", 0)

AGENT = Permissions(
    capabilities=frozenset({"example_stock:list", "example_invoice:read"}),
    denied_columns={"example_stock": frozenset({"supplier"})},
    row_filters={"example_stock": RowFilter(required=(IN_STOCK,))},
    budgets=(Budget("calls", "day", 2000),), on_behalf_only=True)


def test_only_what_both_hold_and_see() -> None:
    person = Permissions(
        capabilities=frozenset({"example_stock:list", "example_payroll:read"}),
        denied_columns={"example_stock": frozenset({"cost"})},
        row_filters={"example_stock": RowFilter(alternatives=((COLOMBO,),))},
        conditions={"example_stock:list": (Condition("args.qty < 10", "small"),)})
    both = intersect(AGENT, person)
    assert both.capabilities == frozenset({"example_stock:list"})
    assert both.denied_for("example_stock") == frozenset({"supplier", "cost"})
    assert both.filter_for("example_stock") == RowFilter(alternatives=((COLOMBO,),),
                                                         required=(IN_STOCK,))
    assert both.conditions_for("example_stock:list") == person.conditions["example_stock:list"]
    assert both.budgets == AGENT.budgets and both.on_behalf_only


def test_two_sets_of_alternatives_admit_only_a_row_both_admit() -> None:
    a = Permissions(capabilities=frozenset({"example_stock:list"}), row_filters={
        "example_stock": RowFilter(alternatives=((COLOMBO,), (JAFFNA,)))})
    b = Permissions(capabilities=frozenset({"example_stock:list"}), row_filters={
        "example_stock": RowFilter(alternatives=((IN_STOCK,),))})
    both = intersect(a, b).filter_for("example_stock")
    assert both is not None
    assert both.admits({"garage": "jaffna", "qty": 3})
    assert not both.admits({"garage": "jaffna", "qty": 0})
    sql, params = compile_filter(both)
    assert params == ["colombo", 0, "jaffna", 0] and " OR " in sql


def test_the_gate_refuses_it_acting_for_nobody() -> None:
    agent = Principal(id="a1", kind="agent", permissions=AGENT)
    with pytest.raises(NotPermitted):
        authorize(agent, "example_stock:list")
    person = Principal(id="u1", kind="human",
                       permissions=Permissions(capabilities=frozenset({"example_stock:list"})))
    acting = agent.for_person(person)
    authorize(acting, "example_stock:list")
    assert acting.on_behalf_of == "u1"
    with pytest.raises(NotPermitted):
        authorize(acting, "example_invoice:read")  # the agent holds it; the person does not


def test_an_unresolved_side_gives_nothing() -> None:
    agent = Principal(id="a1", kind="agent", permissions=AGENT)
    acting = agent.for_person(Principal(id="u1", kind="human"))
    assert acting.permissions == Permissions(on_behalf_only=True)
    with pytest.raises(ValueError, match="only an agent"):
        Principal(id="u1", kind="human", on_behalf_of="u2")
