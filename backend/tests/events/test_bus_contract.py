"""The contract every EventBus honours — run against the in-memory and Redis adapters.

If only the Redis bus redelivered, no development environment would ever
exercise the idempotency at-least-once delivery demands. These tests are what
keep the two adapters honest with each other.
"""

from __future__ import annotations

import logging
import time

import pytest

from agent.authz import Permissions, Predicate, Principal, RowFilter
from agent.events import Actor, SubscriptionRefused
from tests.events.conftest import (
    FAST,
    BusFactory,
    FakeResolver,
    Recorder,
    make_event,
    owned,
    system,
    wait_until,
)


def test_every_subscription_receives_every_event_in_order(make_bus: BusFactory) -> None:
    bus = make_bus()
    audit, buddy = Recorder(), Recorder()
    bus.subscribe(system("audit", audit))
    bus.subscribe(system("buddy", buddy))
    bus.start()

    events = [make_event(entity_id=str(n)) for n in range(5)]
    for event in events:
        bus.publish(event)

    expected = [e.header.id for e in events]
    assert wait_until(lambda: audit.ids == expected and buddy.ids == expected)


def test_an_event_arrives_intact(make_bus: BusFactory) -> None:
    bus = make_bus()
    seen = Recorder()
    bus.subscribe(system("audit", seen))
    bus.start()

    sent = make_event(
        "example_employee:archive", outcome="failed", entity_id="e7", tenant_id="t1",
        actor=Actor(id="buddy-1", kind="agent", acting_for="u1"),
        failure="NotPermitted", correlation_id="req-1",
    )
    bus.publish(sent)

    assert wait_until(lambda: len(seen.events) == 1)
    assert seen.events[0] == sent


def test_a_failing_subscriber_gets_the_event_again(make_bus: BusFactory) -> None:
    bus = make_bus()
    flaky = Recorder(fail_times=FAST.max_attempts - 1)
    bus.subscribe(system("audit", flaky))
    bus.start()

    event = make_event()
    bus.publish(event)

    assert wait_until(lambda: flaky.ids == [event.header.id])
    assert flaky.attempts[event.header.id] == FAST.max_attempts


def test_one_subscriber_failing_does_not_hold_back_another(make_bus: BusFactory) -> None:
    bus = make_bus()
    broken, healthy = Recorder(fail_times=1_000), Recorder()
    bus.subscribe(system("broken", broken))
    bus.subscribe(system("healthy", healthy))
    bus.start()

    event = make_event()
    bus.publish(event)

    assert wait_until(lambda: healthy.ids == [event.header.id])


def test_a_poison_event_is_dropped_and_logged_without_wedging_the_rest(
    make_bus: BusFactory, caplog: pytest.LogCaptureFixture
) -> None:
    bus = make_bus()
    poison, fine = make_event(), make_event()
    seen = Recorder(fail_ids=frozenset({poison.header.id}))
    bus.subscribe(system("audit", seen))
    bus.start()

    with caplog.at_level(logging.ERROR, logger="agent.events"):
        bus.publish(poison)
        bus.publish(fine)
        assert wait_until(lambda: seen.ids == [fine.header.id])
        assert wait_until(lambda: "gave up on event" in caplog.text)

    assert seen.attempts[poison.header.id] == FAST.max_attempts
    assert poison.header.id in caplog.text


def test_publishing_does_not_wait_for_a_slow_subscriber(make_bus: BusFactory) -> None:
    bus = make_bus()
    bus.subscribe(system("slow", lambda _event: time.sleep(0.2)))
    bus.start()

    started = time.monotonic()
    for _ in range(20):
        bus.publish(make_event())

    assert time.monotonic() - started < 0.2


def test_a_subscription_name_is_unique(make_bus: BusFactory) -> None:
    bus = make_bus()
    bus.subscribe(system("audit", Recorder()))
    with pytest.raises(ValueError, match="already exists"):
        bus.subscribe(system("audit", Recorder()))


def test_subscribing_after_start_still_delivers(make_bus: BusFactory) -> None:
    bus = make_bus()
    bus.start()
    late = Recorder()
    bus.subscribe(system("late", late))

    event = make_event()
    bus.publish(event)

    assert wait_until(lambda: late.ids == [event.header.id])


# ── Delivery-time authorization, per subscription ───────────────────
#
# The heart of CRADLE-DECISIONS.md #4: one event, several subscribers, each receiving
# only what their own current permissions allow — and one subscriber's denial
# never withholding the event from another.

UPDATED = "example_employee.update.succeeded"
TRUMP = {"id": "e-45", "name": "Donald", "department": "finance", "salary": 400_000}


def _principal(pid: str, tenant: str | None = None) -> Principal:
    return Principal(id=pid, kind="human", tenant_id=tenant)


def _can_update(*, denied: set[str] | None = None, rows: RowFilter | None = None) -> Permissions:
    return Permissions(
        capabilities=frozenset({"example_employee:update"}),
        denied_columns={"example_employee": frozenset(denied)} if denied else {},
        row_filters={"example_employee": rows} if rows else {},
    )


def test_one_event_reaches_each_subscriber_as_their_permissions_allow(
    make_bus: BusFactory,
) -> None:
    resolver = FakeResolver(
        hr=_can_update(),
        alice=_can_update(denied={"salary"}),
        bob=_can_update(rows=RowFilter(required=(Predicate("department", "eq", "engineering"),))),
    )
    bus = make_bus(resolver)
    audit, hr, alice, bob = Recorder(), Recorder(), Recorder(), Recorder()
    bus.subscribe(system("audit", audit))
    bus.subscribe(owned("hr", _principal("hr"), hr, UPDATED))
    bus.subscribe(owned("alice", _principal("alice"), alice, UPDATED))
    bus.subscribe(owned("bob", _principal("bob"), bob, UPDATED))
    bus.start()

    trump, engineer = make_event("example_employee:update", body=TRUMP), make_event(
        "example_employee:update", body={**TRUMP, "id": "e-1", "department": "engineering"}
    )
    bus.publish(trump)
    bus.publish(engineer)

    assert wait_until(lambda: len(audit.events) == 2 and len(hr.events) == 2
                      and len(alice.events) == 2 and len(bob.events) == 1)
    assert audit.bodies[0] == TRUMP and hr.bodies[0] == TRUMP
    assert "salary" not in alice.bodies[0] and alice.bodies[0]["name"] == "Donald"
    assert bob.ids == [engineer.header.id]  # Trump is skipped — for Bob only


def test_revoking_a_permission_stops_delivery_on_the_next_event(make_bus: BusFactory) -> None:
    """Resolved per delivery, not snapshotted at subscribe time."""
    resolver = FakeResolver(alice=_can_update())
    bus = make_bus(resolver)
    alice = Recorder()
    bus.subscribe(owned("alice", _principal("alice"), alice, UPDATED))
    bus.start()

    first = make_event("example_employee:update", body=TRUMP)
    bus.publish(first)
    assert wait_until(lambda: alice.ids == [first.header.id])

    resolver.by_principal["alice"] = Permissions()  # removed from the group
    bus.publish(make_event("example_employee:update", body=TRUMP))

    assert not wait_until(lambda: len(alice.events) > 1, timeout=0.5)
    assert alice.ids == [first.header.id]


def test_a_subscription_the_owner_is_not_entitled_to_is_refused(make_bus: BusFactory) -> None:
    """Nothing on the resource hears nothing; a read capability hears successes
    only (EVENT-DRIVEN-WORK.md §2) — so failures are refused to it."""
    unrelated = make_bus(FakeResolver(alice=Permissions(capabilities=frozenset({"payroll:run"}))))
    with pytest.raises(SubscriptionRefused, match="example_employee.update.succeeded"):
        unrelated.subscribe(owned("alice", _principal("alice"), Recorder(), UPDATED))
    reader = make_bus(FakeResolver(alice=Permissions(capabilities=frozenset({"example_employee:read"}))))
    with pytest.raises(SubscriptionRefused, match="example_employee.update.failed"):
        reader.subscribe(owned("alice", _principal("alice"), Recorder(), "example_employee.update.failed"))


def test_a_subscriber_only_receives_the_event_types_it_asked_for(make_bus: BusFactory) -> None:
    bus = make_bus(FakeResolver(alice=_can_update()))
    alice = Recorder()
    bus.subscribe(owned("alice", _principal("alice"), alice, UPDATED))
    bus.start()

    failed = make_event("example_employee:update", outcome="failed")
    wanted = make_event("example_employee:update", body=TRUMP)
    bus.publish(failed)
    bus.publish(wanted)

    assert wait_until(lambda: alice.ids == [wanted.header.id])


def test_events_never_cross_tenants(make_bus: BusFactory) -> None:
    """Whatever the grants say. A multi-tenant case from the first commit, because
    an optional dimension is an under-exercised one."""
    bus = make_bus(FakeResolver(alice=_can_update()))
    alice = Recorder()
    bus.subscribe(owned("alice", _principal("alice", tenant="t1"), alice, UPDATED))
    bus.start()

    other_tenant = make_event("example_employee:update", body=TRUMP, tenant_id="t2")
    own_tenant = make_event("example_employee:update", body=TRUMP, tenant_id="t1")
    bus.publish(other_tenant)
    bus.publish(own_tenant)

    assert wait_until(lambda: alice.ids == [own_tenant.header.id])


def test_a_permission_lookup_that_fails_is_retried_not_decided(make_bus: BusFactory) -> None:
    """A database outage must read as neither "denied" (a lost event) nor "allowed"."""
    calls: list[int] = []

    def flaky(principal: Principal) -> Permissions:
        calls.append(1)
        if len(calls) == 2:  # call 1 is the subscribe-time check; fail the first delivery
            raise ConnectionError("database down")
        return _can_update()

    bus = make_bus(flaky)
    alice = Recorder()
    bus.subscribe(owned("alice", _principal("alice"), alice, UPDATED))
    bus.start()

    event = make_event("example_employee:update", body=TRUMP)
    bus.publish(event)

    assert wait_until(lambda: alice.ids == [event.header.id])
    assert len(calls) >= 3
