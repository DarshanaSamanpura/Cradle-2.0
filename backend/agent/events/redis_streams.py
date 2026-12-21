"""The Redis Streams event bus — for more than one process.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Transport: Redis Streams, not
Pub/Sub").

**Streams, deliberately not Pub/Sub.** Pub/Sub is fire-and-forget: a subscriber
that is down when an event fires never sees it, so an audit outage would
permanently lose records during exactly the incidents they exist for. Streams
give a persistent log, consumer groups, acknowledgement and replay.

* ``publish`` hands off to a bounded local queue; one thread ``XADD``s from it,
  so an unreachable Redis costs the request nothing and is logged, never raised.
* Every subscription is a consumer group, so each reads its own copy of every
  entry. ``DeliveryGate.admit`` judges that copy just before the handler; an
  event the subscriber may not see is ``XACK``ed for *that group only* — every
  other group still reads the entry.
* An event is ``XACK``ed only after its handler returns, so a handler that raises leaves it pending, and it is
  reclaimed with ``XAUTOCLAIM`` once idle for the retry delay — by this process
  or, if this one died, by another replica's consumer in the same group.
* The stream is a buffer, not the record: ``MAXLEN`` caps it, and each sink owns
  its own retention. It does hold **real data** — full bodies, filtered on read,
  not on write — so Redis is secured like a database, not treated as a cache.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
from collections import deque
from typing import Any

import redis

from agent.events.delivery import DeliveryGate, Subscription
from agent.events.event import DeliveryPolicy, Event
from agent.events.memory import DEFAULT_MAXLEN

log = logging.getLogger(__name__)

DEFAULT_STREAM = "cradle:events"
_FIELD = "event"
_BATCH = 64


class RedisStreamsEventBus:
    """``EventBus`` over one Redis stream."""

    name = "redis"

    def __init__(
        self,
        client: redis.Redis,
        *,
        stream: str = DEFAULT_STREAM,
        maxlen: int = DEFAULT_MAXLEN,
        policy: DeliveryPolicy | None = None,
        block_ms: int = 1000,
        gate: DeliveryGate | None = None,
    ) -> None:
        if maxlen < 1:
            raise ValueError("maxlen must be at least 1")
        self._redis = client
        self._stream = stream
        self._maxlen = maxlen
        self._policy = policy or DeliveryPolicy()
        self._block_ms = block_ms
        self._gate = gate or DeliveryGate()
        self._consumer = f"{socket.gethostname()}-{os.getpid()}"
        self._subscriptions: list[Subscription] = []
        self._threads: list[threading.Thread] = []
        self._outbox: deque[Event] = deque()
        self._outbox_ready = threading.Condition()
        self._stop = threading.Event()
        self._started = False

    @classmethod
    def from_url(cls, url: str, **kwargs: Any) -> RedisStreamsEventBus:
        # RESP2 pinned: the stream commands' reply shapes differ under RESP3,
        # and parsing below assumes the long-standing list-of-pairs form.
        client = redis.Redis.from_url(url, decode_responses=True, protocol=2)
        return cls(client, **kwargs)

    # ── Publishing ──────────────────────────────────────────────────

    def publish(self, event: Event) -> None:
        with self._outbox_ready:
            if len(self._outbox) >= self._maxlen:
                dropped = self._outbox.popleft()
                log.warning(
                    "event bus outbox is full (%d) — dropped oldest event %s (%s)",
                    self._maxlen, dropped.header.id, dropped.key,
                )
            self._outbox.append(event)
            self._outbox_ready.notify()

    def _next_outgoing(self) -> Event | None:
        with self._outbox_ready:
            while not self._outbox and not self._stop.is_set():
                self._outbox_ready.wait()
            return self._outbox.popleft() if self._outbox else None

    def _run_publisher(self) -> None:
        while (event := self._next_outgoing()) is not None:
            try:
                self._redis.xadd(
                    self._stream, {_FIELD: event.to_json()},
                    maxlen=self._maxlen, approximate=True,
                )
            except redis.RedisError:
                # Loud on purpose: a broken bus must be distinguishable from a
                # quiet period, or the gap is undetectable after the fact.
                log.exception("publishing event %s (%s) to Redis failed — event lost",
                              event.header.id, event.key)

    # ── Subscribing ─────────────────────────────────────────────────

    def subscribe(self, subscription: Subscription) -> None:
        """Check the owner's entitlement, then create the consumer group if
        absent. Raises ``SubscriptionRefused``, or a Redis error if Redis is
        unreachable — called at startup, where failing names the cause."""
        self._gate.check(subscription)
        name = subscription.name
        if any(s.name == name for s in self._subscriptions):
            raise ValueError(f"a subscription named {name!r} already exists")
        try:
            # "$": a new subscription starts from now rather than replaying
            # whatever the capped stream still holds from before it existed.
            self._redis.xgroup_create(self._stream, name, id="$", mkstream=True)
        except redis.ResponseError as err:
            if "BUSYGROUP" not in str(err):
                raise
        self._subscriptions.append(subscription)
        if self._started:
            self._spawn(self._run_consumer, subscription, f"event-bus:{name}")

    def _run_consumer(self, sub: Subscription) -> None:
        while not self._stop.is_set():
            try:
                self._reclaim(sub)
                self._read_new(sub)
            except redis.RedisError:
                log.exception("event bus consumer %r lost Redis — retrying", sub.name)
                self._stop.wait(self._policy.retry_delay)

    def _read_new(self, sub: Subscription) -> None:
        replies: Any = self._redis.xreadgroup(
            sub.name, self._consumer, {self._stream: ">"},
            count=_BATCH, block=self._block_ms,
        )
        for _stream, messages in replies or []:
            for message_id, fields in messages:
                self._handle(sub, message_id, fields)

    def _reclaim(self, sub: Subscription) -> None:
        """Take back events whose handler failed, once they have idled long enough."""
        reply: Any = self._redis.xautoclaim(
            self._stream, sub.name, self._consumer,
            min_idle_time=int(self._policy.retry_delay * 1000),
            start_id="0-0", count=_BATCH,
        )
        for message_id, fields in reply[1]:
            self._handle(sub, message_id, fields)

    def _handle(self, sub: Subscription, message_id: str, fields: dict[str, str] | None) -> None:
        try:
            event = Event.from_json((fields or {})[_FIELD])
        except (KeyError, ValueError, TypeError):
            # Trimmed by MAXLEN while pending, or not ours. Retrying cannot help.
            log.error("event bus %r: unreadable message %s — acknowledged and skipped",
                      sub.name, message_id)
            self._redis.xack(self._stream, sub.name, message_id)
            return
        try:
            # A failed permission lookup is retried like a failed handler.
            admitted = self._gate.admit(sub, event)
            if admitted is not None:
                sub.handler(admitted)
        except Exception:
            self._after_failure(sub, message_id, event)
            return
        self._redis.xack(self._stream, sub.name, message_id)

    def _after_failure(self, sub: Subscription, message_id: str, event: Event) -> None:
        attempts = self._deliveries(sub, message_id)
        log.exception(
            "subscriber %r failed on event %s (%s), attempt %d/%d",
            sub.name, event.header.id, event.key, attempts, self._policy.max_attempts,
        )
        if attempts >= self._policy.max_attempts:
            log.error(
                "subscriber %r gave up on event %s (%s) after %d attempts — event dropped",
                sub.name, event.header.id, event.key, attempts,
            )
            self._redis.xack(self._stream, sub.name, message_id)

    def _deliveries(self, sub: Subscription, message_id: str) -> int:
        pending: Any = self._redis.xpending_range(
            self._stream, sub.name, min=message_id, max=message_id, count=1
        )
        return int(pending[0]["times_delivered"]) if pending else self._policy.max_attempts

    # ── Lifecycle ───────────────────────────────────────────────────

    def _spawn(self, target: Any, arg: Any, name: str) -> None:
        args = () if arg is None else (arg,)
        thread = threading.Thread(target=target, args=args, name=name, daemon=True)
        thread.start()
        self._threads.append(thread)

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._spawn(self._run_publisher, None, "event-bus:publisher")
        for sub in self._subscriptions:
            self._spawn(self._run_consumer, sub, f"event-bus:{sub.name}")

    def close(self, timeout: float = 5.0) -> None:
        """Flush what is queued for Redis, then stop every thread."""
        with self._outbox_ready:
            self._stop.set()
            self._outbox_ready.notify_all()
        for thread in self._threads:
            thread.join(timeout)
        if self._outbox:
            log.error("event bus closed with %d unpublished event(s) — lost", len(self._outbox))
        self._threads.clear()
        self._started = False
        self._redis.close()
