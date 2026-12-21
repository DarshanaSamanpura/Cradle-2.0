"""Shared fixtures for the event bus suites.

The Redis adapter is tested against a real throwaway Redis, for the same reason
the app database is tested against a real PostgreSQL: a fake would keep the
suite Docker-free but stop it exercising consumer groups, pending entries and
redelivery — which is most of what the Redis adapter is.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from agent.authz import Permissions, Principal
from agent.events import (
    Actor,
    DeliveryGate,
    DeliveryPolicy,
    EntityRef,
    Event,
    EventBus,
    Header,
    InMemoryEventBus,
    PermissionResolver,
    Subscriber,
    Subscription,
    SystemOwner,
)

# Fast enough that redelivery tests finish in well under a second, slow enough
# that a retry is observably a retry rather than a tight loop.
FAST = DeliveryPolicy(max_attempts=3, retry_delay=0.05)


@pytest.fixture(scope="session")
def redis_url() -> Iterator[str]:
    """A throwaway Redis shared by the session. Each test uses its own stream."""
    from testcontainers.community.redis import RedisContainer

    try:
        container = RedisContainer("redis:7-alpine")
        container.start()
    except Exception as err:  # noqa: BLE001 — every docker failure tells the same story
        pytest.fail(f"Could not start a Redis test container (Docker running?): {err}",
                    pytrace=False)
    try:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(6379)
        yield f"redis://{host}:{port}/0"
    finally:
        container.stop()


def make_event(
    capability: str = "example_employee:read",
    *,
    outcome: str = "succeeded",
    body: Any = None,
    entity_id: str | None = None,
    tenant_id: str | None = None,
    actor: Actor | None = None,
    **header: Any,
) -> Event:
    """An event as ``@requires`` would emit it, with any header field overridable."""
    return Event(
        header=Header(
            capability=capability,
            outcome=outcome,  # type: ignore[arg-type]
            actor=actor or Actor(id="u1", kind="human", acting_for="u1"),
            entity=EntityRef(type=capability.split(":", 1)[0], id=entity_id),
            source="tests.fixture",
            tenant_id=tenant_id,
            **header,
        ),
        body=body,
    )


def system(name: str, handler: Subscriber, event_types: set[str] | None = None) -> Subscription:
    """A subscription every event reaches unfiltered — how audit subscribes."""
    return Subscription(name=name, owner=SystemOwner(name), handler=handler,
                        event_types=None if event_types is None else frozenset(event_types))


def owned(name: str, owner: Principal, handler: Subscriber, *event_types: str) -> Subscription:
    """A principal's subscription — every delivery passes the owner's permissions."""
    return Subscription(name=name, owner=owner, handler=handler,
                        event_types=frozenset(event_types))


class FakeResolver:
    """Permissions per principal id, editable mid-test — which is how revocation
    is simulated. Anyone not listed resolves to nothing."""

    def __init__(self, **by_principal: Permissions) -> None:
        self.by_principal = dict(by_principal)
        self.calls = 0
        self._lock = threading.Lock()

    def __call__(self, principal: Principal) -> Permissions:
        with self._lock:
            self.calls += 1
            return self.by_principal.get(principal.acts_for, Permissions())


class Recorder:
    """A subscriber that remembers what it saw. Thread-safe — buses call it from
    their own threads."""

    def __init__(self, fail_times: int = 0, fail_ids: frozenset[str] = frozenset()):
        self.events: list[Event] = []
        self.attempts: dict[str, int] = {}
        self._fail_times = fail_times
        self._fail_ids = fail_ids
        self._lock = threading.Lock()

    def __call__(self, event: Event) -> None:
        event_id = event.header.id
        with self._lock:
            self.attempts[event_id] = self.attempts.get(event_id, 0) + 1
            if event_id in self._fail_ids or self.attempts[event_id] <= self._fail_times:
                raise RuntimeError(f"subscriber failure on {event_id}")
            self.events.append(event)

    @property
    def ids(self) -> list[str]:
        with self._lock:
            return [e.header.id for e in self.events]

    @property
    def bodies(self) -> list[Any]:
        with self._lock:
            return [e.body for e in self.events]


def wait_until(predicate: Callable[[], bool], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


BusFactory = Callable[..., EventBus]


@pytest.fixture(params=["memory", "redis"])
def make_bus(request: pytest.FixtureRequest) -> Iterator[BusFactory]:
    """Builds unstarted buses of one kind, closing them all afterwards.

    Parametrised, so every test taking it is a contract test run against both
    adapters — the point being that they behave alike where it matters,
    delivery-time authorization above all.
    """
    buses: list[EventBus] = []

    def factory(resolver: PermissionResolver | None = None) -> EventBus:
        gate = DeliveryGate(resolver)
        bus: EventBus
        if request.param == "memory":
            bus = InMemoryEventBus(policy=FAST, gate=gate)
        else:
            from agent.events.redis_streams import RedisStreamsEventBus

            bus = RedisStreamsEventBus.from_url(
                request.getfixturevalue("redis_url"),
                stream=f"test:{uuid.uuid4()}", policy=FAST, block_ms=50, gate=gate,
            )
        buses.append(bus)
        return bus

    yield factory
    for bus in buses:
        bus.close(timeout=2)
