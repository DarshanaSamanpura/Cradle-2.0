"""Which seats an event is for — the live subscriptions, read for the runtime.

A cache refreshed every few seconds, so routing an event costs no query; a new
or retired subscription takes effect within that interval on every pod.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass

from agent.seats import control
from agent.transactions import connection, transactional


@dataclass(frozen=True)
class SeatSubscription:
    seat_id: str
    agent_id: str
    event_key: str
    filter: str | None = None


@transactional
def load() -> list[SeatSubscription]:
    """Every live subscription of a live agent seat not stopped (#92), with the agent
    holding it now."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT s.seat_id, h.holder_id, s.event_key, s.filter FROM seat_subscriptions s "
            "JOIN positions p ON p.id = s.seat_id AND p.retired_at IS NULL "
            "AND p.seat_type = 'agent' AND " + control.RUNNING + " "  # nosec B608 — fixed text
            "JOIN position_holders h ON h.position_id = s.seat_id AND h.until IS NULL "
            "WHERE s.retired_at IS NULL")
        return [SeatSubscription(str(r["seat_id"]), str(r["holder_id"]), r["event_key"],
                                 r["filter"]) for r in cur.fetchall()]


class Routes:
    """Subscriptions by event key, reloaded when older than ``refresh_seconds``."""

    def __init__(self, refresh_seconds: float) -> None:
        self._refresh = refresh_seconds
        self._by_key: dict[str, list[SeatSubscription]] = {}
        self._loaded = 0.0
        self._lock = threading.Lock()

    def for_event(self, key: str) -> Sequence[SeatSubscription]:
        with self._lock:
            if time.monotonic() - self._loaded >= self._refresh:
                self._reload()
            return tuple(self._by_key.get(key, ()))

    def reload(self) -> None:
        with self._lock:
            self._reload()

    def _reload(self) -> None:
        by_key: dict[str, list[SeatSubscription]] = {}
        for sub in load():
            by_key.setdefault(sub.event_key, []).append(sub)
        self._by_key = by_key
        self._loaded = time.monotonic()
