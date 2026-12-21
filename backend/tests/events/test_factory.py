"""Tests for agent/events/factory.py — EVENT_BUS selection."""

from __future__ import annotations

import sys

import pytest

from agent.events import InMemoryEventBus, make_event_bus
from agent.settings import Settings


def test_memory_is_the_default() -> None:
    bus = make_event_bus(Settings(event_bus_maxlen=7))
    assert isinstance(bus, InMemoryEventBus)
    assert bus._maxlen == 7


def test_the_default_does_not_import_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    """`make dev` must need nothing but Python."""
    monkeypatch.delitem(sys.modules, "agent.events.redis_streams", raising=False)
    make_event_bus(Settings())
    assert "agent.events.redis_streams" not in sys.modules


def test_redis_without_a_url_fails_naming_the_variable() -> None:
    with pytest.raises(ValueError, match="REDIS_URL"):
        make_event_bus(Settings(event_bus="redis", redis_url="  "))


def test_redis_with_a_url_builds_the_streams_bus() -> None:
    from agent.events.redis_streams import RedisStreamsEventBus

    bus = make_event_bus(Settings(event_bus="redis", redis_url="redis://localhost:6379/0"))
    assert isinstance(bus, RedisStreamsEventBus)
    bus.close(timeout=0)


def test_the_resolver_reaches_the_delivery_gate() -> None:
    """Without it, no principal could subscribe — the gate would refuse."""
    from agent.authz import Permissions, Principal
    from agent.events import Subscription, SubscriptionRefused

    bus = make_event_bus(Settings(), resolver=lambda _p: Permissions())
    owner = Principal(id="alice", kind="human")
    with pytest.raises(SubscriptionRefused, match="may not hear"):
        bus.subscribe(Subscription("alice", owner, lambda _e: None,
                                   frozenset({"example_employee.read.succeeded"})))
