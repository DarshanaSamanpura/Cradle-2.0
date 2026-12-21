"""Tests for agent/events/redis_streams.py beyond the shared contract."""

from __future__ import annotations

import logging
import uuid

import pytest
import redis

from agent.events.redis_streams import RedisStreamsEventBus
from tests.events.conftest import FAST, Recorder, make_event, system, wait_until


def _bus(url: str, stream: str | None = None, **kwargs: object) -> RedisStreamsEventBus:
    return RedisStreamsEventBus.from_url(
        url, stream=stream or f"test:{uuid.uuid4()}", policy=FAST, block_ms=50, **kwargs
    )


def test_maxlen_must_be_positive(redis_url: str) -> None:
    with pytest.raises(ValueError, match="maxlen"):
        _bus(redis_url, maxlen=0)


def test_a_restarted_process_resumes_its_subscription(redis_url: str) -> None:
    """The consumer group outlives the process: events published while the
    subscriber was down are delivered when it comes back. This is the property
    Pub/Sub lacks and the reason Streams was chosen."""
    stream = f"test:{uuid.uuid4()}"
    first = _bus(redis_url, stream)
    first.subscribe(system("audit", Recorder()))
    first.close()

    publisher = _bus(redis_url, stream)
    publisher.start()
    missed = make_event()
    publisher.publish(missed)
    publisher.close()  # flushes the outbox to Redis

    seen = Recorder()
    resumed = _bus(redis_url, stream)
    resumed.subscribe(system("audit", seen))  # BUSYGROUP — the group already exists
    resumed.start()
    try:
        assert wait_until(lambda: seen.ids == [missed.header.id])
    finally:
        resumed.close()


def test_the_stream_is_capped(redis_url: str) -> None:
    stream = f"test:{uuid.uuid4()}"
    bus = _bus(redis_url, stream, maxlen=10)
    bus.start()
    for _ in range(500):
        bus.publish(make_event())
    bus.close()

    client = redis.Redis.from_url(redis_url)
    try:
        # Approximate trimming: Redis trims whole nodes, so "about" the cap.
        assert client.xlen(stream) < 500
    finally:
        client.close()


def test_an_unreadable_message_is_acknowledged_and_skipped(
    redis_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    stream = f"test:{uuid.uuid4()}"
    seen = Recorder()
    bus = _bus(redis_url, stream)
    bus.subscribe(system("audit", seen))
    bus.start()

    client = redis.Redis.from_url(redis_url, decode_responses=True)
    try:
        with caplog.at_level(logging.ERROR, logger="agent.events"):
            client.xadd(stream, {"something": "else"})
            good = make_event()
            bus.publish(good)
            assert wait_until(lambda: seen.ids == [good.header.id])
        assert "unreadable message" in caplog.text
        # The good event is acknowledged after its handler returns, so wait for it.
        assert wait_until(lambda: client.xpending(stream, "audit")["pending"] == 0)
    finally:
        client.close()
        bus.close()


def test_an_unreachable_redis_loses_the_event_loudly_but_never_raises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    bus = RedisStreamsEventBus.from_url("redis://127.0.0.1:1/0", policy=FAST)
    bus.start()
    with caplog.at_level(logging.ERROR, logger="agent.events"):
        bus.publish(make_event())  # must not raise into the caller
        assert wait_until(lambda: "event lost" in caplog.text)
    bus.close(timeout=2)


def test_subscribing_needs_redis_and_says_so_at_startup() -> None:
    bus = RedisStreamsEventBus.from_url("redis://127.0.0.1:1/0", policy=FAST)
    with pytest.raises(redis.ConnectionError):
        bus.subscribe(system("audit", Recorder()))


def test_a_consumer_survives_losing_redis(caplog: pytest.LogCaptureFixture) -> None:
    """Started against nothing, the consumer logs and keeps retrying rather than
    dying — so a Redis blip does not silently end the subscription."""
    bus = RedisStreamsEventBus.from_url("redis://127.0.0.1:1/0", policy=FAST, block_ms=10)
    # Registered directly: subscribe() would refuse, needing Redis to create the group.
    bus._subscriptions.append(system("audit", Recorder()))
    with caplog.at_level(logging.ERROR, logger="agent.events"):
        bus.start()
        assert wait_until(lambda: "lost Redis" in caplog.text)
    bus.close(timeout=2)


def test_close_reports_events_it_could_not_flush(caplog: pytest.LogCaptureFixture) -> None:
    bus = RedisStreamsEventBus.from_url("redis://127.0.0.1:1/0", policy=FAST)
    bus.publish(make_event())  # never started, so the outbox is never drained
    with caplog.at_level(logging.ERROR, logger="agent.events"):
        bus.close(timeout=0.1)
    assert "unpublished" in caplog.text
