"""Tests for agent/events/delivery.py — the gate, without a bus around it.

The contract suite proves both adapters route through the gate; this file pins
the gate's own rules, especially the fail-closed ones.
"""

from __future__ import annotations

import pytest

from agent.authz import Permissions, Predicate, Principal, RowFilter, requires
from agent.events import DeliveryGate, SubscriptionRefused
from agent.events.delivery import _SKIP, shape
from tests.events.conftest import FakeResolver, Recorder, make_event, owned, system

ALICE = Principal(id="alice", kind="human")
FINANCE_ONLY = RowFilter(required=(Predicate("department", "eq", "finance"),))
READ = Permissions(capabilities=frozenset({"example_employee:read"}))
READ_EVENT = "example_employee.read.succeeded"


def _gate(permissions: Permissions = READ) -> DeliveryGate:
    return DeliveryGate(FakeResolver(alice=permissions))


# ── At subscribe time ───────────────────────────────────────────────


def test_a_system_owner_may_subscribe_to_everything() -> None:
    DeliveryGate().check(system("audit", Recorder()))


def test_a_principal_must_name_event_types() -> None:
    with pytest.raises(SubscriptionRefused, match="must name the event types"):
        _gate().check(owned("alice", ALICE, Recorder()))


def test_without_a_resolver_no_principal_can_subscribe() -> None:
    """Single-fabric mode: no database, so nobody's permissions can be checked."""
    with pytest.raises(SubscriptionRefused, match="no permission resolver"):
        DeliveryGate().check(owned("alice", ALICE, Recorder(), READ_EVENT))


def test_something_that_is_not_an_event_type_is_refused() -> None:
    with pytest.raises(SubscriptionRefused, match="not event types: example_employee:read"):
        _gate().check(owned("alice", ALICE, Recorder(), "example_employee:read"))


def test_the_refusal_names_what_was_refused() -> None:
    """So a Buddy can explain it rather than failing silently."""
    with pytest.raises(SubscriptionRefused) as refused:
        _gate().check(owned("alice", ALICE, Recorder(), READ_EVENT, "example_employee.archive.failed"))
    assert refused.value.reason.startswith("alice may not hear: example_employee.archive.failed")


def test_an_entitled_subscription_passes() -> None:
    _gate().check(owned("alice", ALICE, Recorder(), READ_EVENT, "example_employee.read.failed"))


def test_a_buddy_is_judged_by_its_owners_permissions() -> None:
    buddy = Principal(id="buddy", kind="agent", owner_id="alice")
    _gate().check(owned("buddy", buddy, Recorder(), READ_EVENT))


# ── At every delivery ───────────────────────────────────────────────


def test_a_system_owner_gets_its_own_copy() -> None:
    """Subscribers on the in-memory bus share one event object; a handler that
    mutated the body must not change what the next subscriber sees."""
    event = make_event(body={"salary": 1})
    delivered = DeliveryGate().admit(system("audit", Recorder()), event)
    assert delivered is not None and delivered.body == event.body
    assert delivered.body is not event.body


def test_unwanted_event_types_are_skipped_even_for_system_owners() -> None:
    sub = system("audit", Recorder(), {"example_employee.update.succeeded"})
    assert DeliveryGate().admit(sub, make_event()) is None


def test_no_resolver_delivers_nothing_to_a_principal() -> None:
    assert DeliveryGate().admit(owned("a", ALICE, Recorder(), READ_EVENT), make_event()) is None


def test_denied_columns_are_stripped_from_the_copy_only() -> None:
    event = make_event(body={"name": "Ada", "salary": 1})
    perms = Permissions(capabilities=READ.capabilities,
                        denied_columns={"example_employee": frozenset({"salary"})})
    delivered = _gate(perms).admit(owned("a", ALICE, Recorder(), READ_EVENT), event)
    assert delivered is not None and delivered.body == {"name": "Ada"}
    assert event.body == {"name": "Ada", "salary": 1}


# ── Shaping a body: levels 3 and 4 ──────────────────────────────────


def test_a_row_the_filter_excludes_is_skipped() -> None:
    assert shape({"department": "hr"}, FINANCE_ONLY, frozenset()) is _SKIP


def test_a_list_keeps_only_the_visible_rows() -> None:
    rows = [{"id": 1, "department": "finance", "salary": 9},
            {"id": 2, "department": "hr", "salary": 9}]
    assert shape(rows, FINANCE_ONLY, frozenset({"salary"})) == [
        {"id": 1, "department": "finance"},
    ]


def test_a_list_with_nothing_visible_is_skipped_not_delivered_empty() -> None:
    """"Someone listed records you cannot see" is itself a disclosure."""
    assert shape([{"department": "hr"}], FINANCE_ONLY, frozenset()) is _SKIP


def test_an_empty_list_stays_an_empty_list() -> None:
    assert shape([], FINANCE_ONLY, frozenset()) == []


@pytest.mark.parametrize("body", [None, "a string", 42])
def test_what_a_row_filter_cannot_judge_is_skipped(body: object) -> None:
    """A failed call has no body; a scalar has no fields. Neither can be shown
    to pass the filter, so neither is delivered."""
    assert shape(body, FINANCE_ONLY, frozenset()) is _SKIP


@pytest.mark.parametrize("body", [None, "a string", 42])
def test_without_a_row_filter_non_row_bodies_are_delivered(body: object) -> None:
    assert shape(body, None, frozenset({"salary"})) == body


def test_non_row_items_in_a_list_are_dropped_under_a_filter() -> None:
    assert shape([{"department": "finance"}, "stray"], FINANCE_ONLY, frozenset()) == [
        {"department": "finance"},
    ]
    assert shape([{"a": 1}, "stray"], None, frozenset()) == [{"a": 1}, "stray"]


# ── Hearing through a read capability (EVENT-DRIVEN-WORK.md §2, #32) ─


@requires("example_invoice:peek", risk="read", entity="invoice_id")
def _peek_invoice(principal: Principal, invoice_id: str) -> None:
    """A read-class capability on the invoice resource, for these tests."""


@requires("example_invoice:approve_test", risk="write", entity="invoice_id")
def _approve_invoice(principal: Principal, invoice_id: str) -> None:
    """A write-class capability on the same resource — it does not let you hear."""


INGESTED = "example_invoice.ingest.succeeded"


def test_a_read_capability_on_the_resource_hears_its_successes() -> None:
    reader = Permissions(capabilities=frozenset({"example_invoice:peek"}))
    _gate(reader).check(owned("m", ALICE, Recorder(), INGESTED))
    event = make_event("example_invoice:ingest", body={"id": "4471", "total": 12400})
    delivered = _gate(reader).admit(owned("m", ALICE, Recorder(), INGESTED), event)
    assert delivered is not None and delivered.body == {"id": "4471", "total": 12400}


def test_a_read_capability_never_hears_failures() -> None:
    reader = Permissions(capabilities=frozenset({"example_invoice:peek"}))
    with pytest.raises(SubscriptionRefused):
        _gate(reader).check(owned("m", ALICE, Recorder(), "example_invoice.ingest.failed"))
    failed = make_event("example_invoice:ingest", outcome="failed")
    assert _gate(reader).admit(owned("m", ALICE, Recorder(), "example_invoice.ingest.failed"),
                               failed) is None


def test_the_emitting_capability_still_hears_both() -> None:
    ingester = Permissions(capabilities=frozenset({"example_invoice:ingest"}))
    sub = owned("i", ALICE, Recorder(), INGESTED, "example_invoice.ingest.failed")
    _gate(ingester).check(sub)
    assert _gate(ingester).admit(sub, make_event("example_invoice:ingest", outcome="failed")) is not None


@pytest.mark.parametrize("held", ["example_invoice:approve_test", "invoice_line:peek", "example_employee:read"])
def test_only_a_read_class_capability_on_the_same_resource_counts(held: str) -> None:
    with pytest.raises(SubscriptionRefused):
        _gate(Permissions(capabilities=frozenset({held}))).check(
            owned("m", ALICE, Recorder(), INGESTED))


def test_hearing_through_read_still_shapes_the_body() -> None:
    reader = Permissions(capabilities=frozenset({"example_invoice:peek"}),
                         denied_columns={"example_invoice": frozenset({"bank_account"})})
    event = make_event("example_invoice:ingest", body={"id": "4471", "bank_account": "LK-001"})
    delivered = _gate(reader).admit(owned("m", ALICE, Recorder(), INGESTED), event)
    assert delivered is not None and delivered.body == {"id": "4471"}
