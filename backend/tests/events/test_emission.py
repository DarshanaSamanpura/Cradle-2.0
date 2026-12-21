"""Tests for agent/events/emission.py — getting events from a call onto the bus."""

from __future__ import annotations

import logging
from decimal import Decimal

import pytest

from agent.authz import NotPermitted, Principal
from agent.events import Event, correlation, emission
from agent.events.emission import Call, held_until_commit
from tests.conftest import ListBus

ALICE = Principal(id="alice", kind="human", tenant_id="t1")


def _call(capability: str = "example_employee:read", *, result: object = None,
          error: BaseException | None = None, principal: object = ALICE,
          entity_id: str | None = None) -> Call:
    return Call(capability=capability, source="svc.fn", principal=principal,
                entity_id=entity_id, result=result, error=error)


def _emit(capability: str = "example_employee:read", error: BaseException | None = None) -> None:
    emission.emit(_call(capability, error=error))


# ── The header ──────────────────────────────────────────────────────


def test_a_human_call_describes_the_human(bus: ListBus) -> None:
    emission.emit(_call("example_employee:get", entity_id="e1"))
    header = bus.published[0].header

    assert (header.actor.id, header.actor.kind, header.actor.acting_for) == (
        "alice", "human", "alice",
    )
    assert (header.entity.type, header.entity.id, header.tenant_id) == ("example_employee", "e1", "t1")
    assert (header.outcome, header.failure, header.source) == ("succeeded", None, "svc.fn")


def test_an_agent_call_names_the_owner_it_acted_for(bus: ListBus) -> None:
    buddy = Principal(id="buddy", kind="agent", owner_id="alice")
    emission.emit(_call(principal=buddy))
    actor = bus.published[0].header.actor
    assert (actor.id, actor.kind, actor.acting_for) == ("buddy", "agent", "alice")


def test_something_that_is_not_a_principal_still_produces_an_event(bus: ListBus) -> None:
    """The malformed call is the one an audit trail most needs to keep."""
    emission.emit(_call(principal=object(), error=AttributeError()))
    actor = bus.published[0].header.actor
    assert (actor.id, actor.kind, actor.acting_for) == ("unknown",) * 3


def test_the_active_correlation_id_is_carried(bus: ListBus) -> None:
    with correlation.scope() as cid:
        _emit()
    assert bus.published[0].header.correlation_id == cid


# ── The body ────────────────────────────────────────────────────────


def test_the_return_value_becomes_the_body(bus: ListBus) -> None:
    emission.emit(_call(result={"id": "e1", "salary": Decimal("100.50")}))
    assert bus.published[0].body == {"id": "e1", "salary": "100.50"}


def test_a_failure_has_no_body_and_records_only_the_exception_type(bus: ListBus) -> None:
    """Exception messages routinely quote the data being processed."""
    emission.emit(_call(error=ValueError("salary 135000 for Grace is out of range")))
    event = bus.published[0]

    assert (event.body, event.header.failure) == (None, "ValueError")
    assert "135000" not in event.to_json()


def test_a_denial_is_a_failure(bus: ListBus) -> None:
    emission.emit(_call(error=NotPermitted("example_employee:read", "alice")))
    assert (bus.published[0].header.outcome, bus.published[0].header.failure) == (
        "failed", "NotPermitted",
    )


def test_an_unpublishable_result_emits_an_empty_body_and_logs(
    bus: ListBus, caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.ERROR, logger="agent.events"):
        emission.emit(_call(result=object()))
    assert bus.published[0].body is None
    assert "cannot be published" in caplog.text


# ── Getting it to the bus ───────────────────────────────────────────


def test_emit_publishes_straight_away_outside_a_transaction(bus: ListBus) -> None:
    _emit()
    assert bus.outcomes == [("example_employee:read", "succeeded")]


def test_no_bus_installed_is_logged_as_a_lost_event(caplog: pytest.LogCaptureFixture) -> None:
    previous = emission.installed()
    emission.install(None)
    try:
        with caplog.at_level(logging.ERROR, logger="agent.events"):
            _emit()
    finally:
        emission.install(previous)
    assert "no event bus installed" in caplog.text


def test_a_bus_that_raises_is_logged_and_never_reaches_the_caller(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Broken(ListBus):
        def publish(self, event: Event) -> None:
            raise ConnectionError("bus down")

    previous = emission.installed()
    emission.install(Broken())
    try:
        with caplog.at_level(logging.ERROR, logger="agent.events"):
            _emit()
    finally:
        emission.install(previous)
    assert "event lost" in caplog.text


def test_an_event_that_cannot_be_built_is_logged_not_raised(
    bus: ListBus, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(_call: Call) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(emission, "_header", explode)
    with caplog.at_level(logging.ERROR, logger="agent.events"):
        _emit()
    assert bus.published == [] and "could not build the event" in caplog.text


# ── Held until commit ───────────────────────────────────────────────


def test_events_are_held_until_the_block_commits(bus: ListBus) -> None:
    with held_until_commit():
        _emit("example_employee:update")
        assert bus.published == []
    assert bus.outcomes == [("example_employee:update", "succeeded")]


def test_a_rollback_discards_successes_but_keeps_failures(bus: ListBus) -> None:
    """A phantom success is evidence of something that never happened; a
    failure was real whether or not the transaction survived."""
    with pytest.raises(RuntimeError), held_until_commit():
        _emit("example_employee:update")
        _emit("example_employee:archive", error=PermissionError())
        raise RuntimeError("rollback")

    assert bus.outcomes == [("example_employee:archive", "failed")]


def test_a_nested_block_defers_to_the_outermost(bus: ListBus) -> None:
    with pytest.raises(RuntimeError), held_until_commit():
        with held_until_commit():
            _emit("example_employee:update")
        assert bus.published == []  # the inner "commit" is not the real one
        raise RuntimeError("outer rollback")

    assert bus.published == []


def test_a_nested_rollback_hands_its_failures_to_the_outer_block(bus: ListBus) -> None:
    with held_until_commit():
        with pytest.raises(RuntimeError), held_until_commit():
            _emit("example_employee:update")
            _emit("example_employee:archive", error=PermissionError())
            raise RuntimeError("savepoint rollback")
        _emit("example_employee:read")
        assert bus.published == []

    assert bus.outcomes == [("example_employee:archive", "failed"), ("example_employee:read", "succeeded")]
