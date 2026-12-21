"""The limits statement: what an agent seat is told it may do (CRADLE-DECISIONS.md #86)."""

from __future__ import annotations

from agent.authz import Principal
from agent.authz.permissions import Budget, Condition, Permissions, Predicate, RowFilter
from agent.seats import authority
from agent.seats.authority import render_authority
from agent.toolkits.adapter import PLATFORM_TOOLS
from agent.tools import CustomTool
from tests.fixtures.services import ap

_TOOLS = {t.name: t for t in ap.TOOLS}
_ASK_OWNER = next(t for t in PLATFORM_TOOLS if t.name == "ask_owner")


def _agent(permissions: Permissions) -> Principal:
    return Principal(id="agent-1", kind="agent", seat_id="00000000-0000-0000-0000-000000000001",
                     permissions=permissions)


def _tools(*names: str) -> list[CustomTool]:
    return [_TOOLS[n] for n in names]


def test_each_delegated_tool_is_listed_with_its_limits_in_the_approved_words() -> None:
    permissions = Permissions(
        capabilities=frozenset({"example_payment_run:prepare", "inbox:ask"}),
        conditions={"example_payment_run:prepare": (
            Condition("args.total <= 25000", "Up to 25,000 a run"),
            Condition("week.prepared_total <= 50000", "and {50,000} a week, set higher up"))},
    )
    text = render_authority(_agent(permissions), [*_tools("prepare_payment_run"), _ASK_OWNER], {})

    assert "- prepare_payment_run: Prepare a payment run" in text
    assert "  Limit: Up to 25,000 a run\n  Limit: and {50,000} a week, set higher up" in text
    assert "Always yours: ask_owner." in text
    assert text.endswith(authority._ELSE)


def test_what_asks_first_and_what_is_pre_authorized_are_said() -> None:
    keys = {"example_payment_run:release", "example_supplier_message:send",
            "example_invoice:annotate", "example_invoice:read"}
    asked = render_authority(_agent(Permissions(capabilities=frozenset(keys))),
                             _tools("release_payment_run", "send_supplier_message",
                                    "annotate_invoice", "read_invoice"), {})
    assert "approval (it cannot be undone)" in asked
    assert "approval (it reaches outside the organization)" in asked
    assert "approval (it is not classified yet)" in asked
    assert asked.count("Asks first") == 3  # reading asks no one

    trusted = render_authority(_agent(Permissions(
        capabilities=frozenset(keys),
        preauthorized=frozenset({"example_supplier_message:send"}))),
        _tools("send_supplier_message"), {})
    assert "Pre-authorized: you may use it without asking" in trusted
    assert "Asks first" not in trusted


def test_hidden_fields_filtered_records_and_budgets_are_told() -> None:
    permissions = Permissions(
        capabilities=frozenset({"example_invoice:read"}),
        denied_columns={"example_invoice": frozenset({"iban", "bank"})},
        row_filters={"example_invoice": RowFilter(required=(Predicate("region", "eq", "EU"),))},
        budgets=(Budget("calls", "day", 200), Budget("messages_sent", "week", 10)),
    )
    text = render_authority(_agent(permissions), _tools("read_invoice"),
                            {"day": {"calls": 120.0}, "week": {"messages_sent": 12.0}})

    assert "- example_invoice: the fields bank, iban are hidden from you." in text
    assert "- example_invoice: you see only some of these records." in text
    assert "- calls: 120 of 200 used today, 80 left." in text
    assert "- messages_sent: 12 of 10 used this week, 0 left." in text


def test_a_seat_with_nothing_delegated_is_told_so() -> None:
    assert render_authority(_agent(Permissions()), [], {}).startswith(
        "You have no tools for the organization's records.")
    unresolved = Principal(id="agent-1", kind="agent")
    assert "no tools" in render_authority(unresolved, _tools("read_invoice"), {})


def test_a_long_list_is_cut_with_a_count(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(authority, "MAX_TOOLS", 2)
    names = ("read_invoice", "match_invoice", "ingest_invoice", "prepare_payment_run")
    permissions = Permissions(capabilities=frozenset(
        {"example_invoice:read", "example_invoice:match", "example_invoice:ingest",
         "example_payment_run:prepare"}))
    text = render_authority(_agent(permissions), _tools(*names), {})

    assert "- read_invoice" in text and "- match_invoice" in text
    assert "- ingest_invoice" not in text
    assert "- and 2 more tools, each described when offered." in text


def test_only_the_first_sentence_of_a_description_is_used() -> None:
    assert authority._first_sentence("Ask once.  Then wait.\nMore.") == "Ask once."
    assert authority._first_sentence("No full stop") == "No full stop"
