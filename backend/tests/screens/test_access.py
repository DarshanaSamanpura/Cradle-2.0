"""What the person asking may not see, as the Screen Assistant is told it
(CRADLE-DECISIONS.md #105): names and rules from the permissions, never a value."""

from __future__ import annotations

from agent.authz.permissions import Permissions, Predicate, RowFilter
from agent.screens.access import NO_LOOKUPS, NOTHING, describe_access, describe_rows
from tests.fixtures.services import ap

FORM_TOOLS = ("list_stock", "read_purchase_order")
COLOMBO = Predicate("garage", "eq", "colombo")

ADVISOR = Permissions(
    capabilities=frozenset({"example_stock:list"}),
    denied_columns={"example_stock": frozenset({"cost"})},
    row_filters={"example_stock": RowFilter(alternatives=((COLOMBO,),))})


def test_a_colombo_advisor_is_described_by_rule_and_name() -> None:
    said = describe_access(ADVISOR, FORM_TOOLS, ap.TOOLS)
    assert said.splitlines() == [
        "- read_purchase_order (Read a purchase order): not available to this person, "
        "so you cannot use it for them.",
        "- stock: they see only records where garage is colombo — your lookups return "
        "only those.",
        "- stock: cost is hidden from them — never in what you look up.",
    ]
    assert "80" not in said and "jaffna" not in said  # rules and names, never data


def test_nothing_hidden_or_nothing_to_look_up() -> None:
    both = Permissions(capabilities=frozenset({"example_stock:list",
                                               "example_purchase_order:read"}))
    assert describe_access(both, FORM_TOOLS, ap.TOOLS) == NOTHING
    assert describe_access(ADVISOR, (), ap.TOOLS) == NO_LOOKUPS
    assert "could not be read" in describe_access(None, FORM_TOOLS, ap.TOOLS)


def test_rows_in_words() -> None:
    either = RowFilter(alternatives=((COLOMBO,), (Predicate("garage", "eq", "jaffna"),)),
                       required=(Predicate("status", "in", ["open", "held"]),
                                 Predicate("closed_at", "is_null")))
    assert describe_rows(either) == ("either (garage is colombo) or (garage is jaffna) and "
                                     "status is one of open, held and closed at is empty")
    assert describe_rows(RowFilter(required=(Predicate("qty", "gte", 1),))) == "qty is at least 1"
