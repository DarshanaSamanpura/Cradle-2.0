"""The in-process event bus — the default, needing nothing but Python.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("The bus is a seam, with an
in-process default").

**Single-process by construction.** Subscribers in another uvicorn worker or
another replica never see these events, which makes this a development and
small-single-process choice, not a small-deployment one. ``backend/.env.example``
says so where someone choosing it will read it.

It behaves like the Redis adapter where that matters: each subscription has its
own bounded queue and its own worker (Redis consumer groups), every delivery
passes the same ``DeliveryGate``, a failing subscriber gets the same event again
(at-least-once), and a full queue drops its oldest event and says so rather than
growing without limit.
"""

from __future__ import annotations

import logging
import threading
from collections import deque

from agent.events.delivery import DeliveryGate, Subscription
from agent.events.event import DeliveryPolicy, Event

log = logging.getLogger(__name__)

DEFAULT_MAXLEN = 10_000


class _Worker:
    """One subscription's queue and the thread draining it."""

    def __init__(
        self, subscription: Subscription, gate: DeliveryGate, *, maxlen: int,
        policy: DeliveryPolicy,
    ) -> None:
        self.name = subscription.name
        self._subscription = subscription
        self._gate = gate
        self._maxlen = maxlen
        self._policy = policy
        self._queue: deque[Event] = deque()
        self._ready = threading.Condition()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def offer(self, event: Event) -> None:
        with self._ready:
            if len(self._queue) >= self._maxlen:
                dropped = self._queue.popleft()
                log.warning(
                    "event bus queue for %r is full (%d) — dropped oldest event %s (%s)",
                    self.name, self._maxlen, dropped.header.id, dropped.key,
                )
            self._queue.append(event)
            self._ready.notify()

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(
                target=self._run, name=f"event-bus:{self.name}", daemon=True
            )
            self._thread.start()

    def close(self, timeout: float) -> None:
        with self._ready:
            self._stop.set()
            self._ready.notify_all()
        if self._thread is not None:
            self._thread.join(timeout)
            if self._thread.is_alive():
                log.error(
                    "event bus subscriber %r did not drain within %.1fs — %d event(s) lost",
                    self.name, timeout, len(self._queue),
                )

    def _next(self) -> Event | None:
        """The next event, or None once stopped and drained."""
        with self._ready:
            while not self._queue and not self._stop.is_set():
                self._ready.wait()
            return self._queue.popleft() if self._queue else None

    def _run(self) -> None:
        while (event := self._next()) is not None:
            self._deliver(event)

    def _deliver(self, event: Event) -> None:
        for attempt in range(1, self._policy.max_attempts + 1):
            try:
                # Inside the attempt: a permission lookup that fails is retried
                # like a failing handler, never decided on a database outage.
                admitted = self._gate.admit(self._subscription, event)
                if admitted is not None:
                    self._subscription.handler(admitted)
                return
            except Exception:
                log.exception(
                    "subscriber %r failed on event %s (%s), attempt %d/%d",
                    self.name, event.header.id, event.key, attempt, self._policy.max_attempts,
                )
            if attempt < self._policy.max_attempts:
                # Returns at once when closing, so shutdown is not held hostage
                # by a subscriber that keeps failing.
                self._stop.wait(self._policy.retry_delay)
        log.error(
            "subscriber %r gave up on event %s (%s) after %d attempts — event dropped",
            self.name, event.header.id, event.key, self._policy.max_attempts,
        )


class InMemoryEventBus:
    """``EventBus`` within one process. See the module docstring for the limits."""

    name = "memory"

    def __init__(
        self, *, maxlen: int = DEFAULT_MAXLEN, policy: DeliveryPolicy | None = None,
        gate: DeliveryGate | None = None,
    ) -> None:
        if maxlen < 1:
            raise ValueError("maxlen must be at least 1")
        self._maxlen = maxlen
        self._policy = policy or DeliveryPolicy()
        self._gate = gate or DeliveryGate()
        self._subscriptions: dict[str, _Worker] = {}
        self._started = False
        self._lock = threading.Lock()

    def subscribe(self, subscription: Subscription) -> None:
        """Register ``subscription``; raises ``SubscriptionRefused`` if its owner
        is not entitled to it."""
        self._gate.check(subscription)
        name = subscription.name
        with self._lock:
            if name in self._subscriptions:
                raise ValueError(f"a subscription named {name!r} already exists")
            sub = _Worker(subscription, self._gate, maxlen=self._maxlen, policy=self._policy)
            self._subscriptions[name] = sub
            if self._started:
                sub.start()

    def start(self) -> None:
        with self._lock:
            self._started = True
            for sub in self._subscriptions.values():
                sub.start()

    def publish(self, event: Event) -> None:
        with self._lock:
            subscriptions = list(self._subscriptions.values())
        for sub in subscriptions:
            sub.offer(event)

    def close(self, timeout: float = 5.0) -> None:
        """Stop accepting work, and give each subscriber ``timeout`` to drain."""
        with self._lock:
            subscriptions = list(self._subscriptions.values())
            self._subscriptions.clear()
            self._started = False
        for sub in subscriptions:
            sub.close(timeout)
