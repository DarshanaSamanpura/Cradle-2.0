"""Tests for agent/events/memory.py beyond the shared contract."""

from __future__ import annotations

import logging
import threading

import pytest

from agent.events import DeliveryPolicy, InMemoryEventBus
from tests.events.conftest import FAST, Recorder, make_event, system, wait_until


def test_maxlen_must_be_positive() -> None:
    with pytest.raises(ValueError, match="maxlen"):
        InMemoryEventBus(maxlen=0)


def test_events_published_before_start_are_delivered_once_started() -> None:
    bus = InMemoryEventBus(policy=FAST)
    seen = Recorder()
    bus.subscribe(system("audit", seen))
    event = make_event()
    bus.publish(event)
    bus.start()
    try:
        assert wait_until(lambda: seen.ids == [event.header.id])
    finally:
        bus.close()


def test_a_full_queue_drops_its_oldest_event_and_says_so(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Bounded, so a stalled subscriber degrades by losing old events rather than
    by consuming all memory — and loudly, so the loss is visible."""
    bus = InMemoryEventBus(maxlen=2, policy=FAST)
    seen = Recorder()
    bus.subscribe(system("audit", seen))
    first, second, third = make_event(), make_event(), make_event()

    with caplog.at_level(logging.WARNING, logger="agent.events"):
        for event in (first, second, third):
            bus.publish(event)  # not started, so nothing drains

    assert "dropped oldest event" in caplog.text and first.header.id in caplog.text
    bus.start()
    try:
        assert wait_until(lambda: seen.ids == [second.header.id, third.header.id])
    finally:
        bus.close()


def test_close_drains_what_is_already_queued() -> None:
    bus = InMemoryEventBus(policy=FAST)
    seen = Recorder()
    bus.subscribe(system("audit", seen))
    bus.start()
    events = [make_event() for _ in range(50)]
    for event in events:
        bus.publish(event)

    bus.close()

    assert seen.ids == [e.header.id for e in events]


def test_close_gives_up_on_a_subscriber_that_will_not_finish(
    caplog: pytest.LogCaptureFixture,
) -> None:
    release = threading.Event()
    bus = InMemoryEventBus(policy=FAST)
    bus.subscribe(system("stuck", lambda _e: release.wait(5)))
    bus.start()
    bus.publish(make_event())
    bus.publish(make_event())

    with caplog.at_level(logging.ERROR, logger="agent.events"):
        bus.close(timeout=0.1)
    release.set()

    assert "did not drain" in caplog.text


def test_closing_skips_the_retry_wait() -> None:
    """Shutdown must not be held hostage by a subscriber that keeps failing."""
    bus = InMemoryEventBus(policy=DeliveryPolicy(max_attempts=50, retry_delay=10))
    failing = Recorder(fail_times=1_000)
    bus.subscribe(system("failing", failing))
    bus.start()
    event = make_event()
    bus.publish(event)
    assert wait_until(lambda: failing.attempts.get(event.header.id, 0) >= 1)

    bus.close(timeout=2)

    assert failing.attempts[event.header.id] == 50
