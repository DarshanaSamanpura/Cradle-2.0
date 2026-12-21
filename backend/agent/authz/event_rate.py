"""A limit on how fast one agent seat raises events, and a breaker behind it.

DERIVED FROM CRADLE-DECISIONS.md #93 (stage B, item 9: a fault in one agent must
not cascade). Every capability call emits an event, so a runaway agent — a loop
on a write — floods the bus and every seat subscribed to what it writes. The gate
counts each agent seat's non-read calls over a rolling minute
(``AGENT_EVENTS_PER_MINUTE``, 60; 0 turns it off) and refuses the next one past
the limit before it runs, so nothing is emitted; its owner gets one ``budget``
item an hour. The ``AGENT_EVENTS_BREAKER``-th minute (3) within an hour in which
the seat was refused stops it with the seat's stop switch (#92), by Cradle, until
a person resumes it, and its owner is told.

Counted in this process's memory: a run is one seat in one worker, so the limit
holds per process. A deployment of several processes allows each its own minute —
a shared count (Redis) is recorded for later.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

WINDOW_SECONDS = 60.0
BREAKER_WINDOW_SECONDS = 3600.0


@dataclass(frozen=True)
class Limits:
    per_minute: int = 60
    breaker: int = 3


_limits = Limits()
_lock = threading.Lock()
_calls: dict[str, deque[float]] = {}
_refused_minutes: dict[str, deque[int]] = {}
_clock: Callable[[], float] = time.monotonic


def configure(limits: Limits) -> None:
    """The application's limits, from ``AGENT_EVENTS_PER_MINUTE`` and ``AGENT_EVENTS_BREAKER``."""
    global _limits
    _limits = limits
    reset()


def limits() -> Limits:
    return _limits


def reset() -> None:
    """Forget every count — at startup, and between tests."""
    with _lock:
        _calls.clear()
        _refused_minutes.clear()


@dataclass(frozen=True)
class Verdict:
    """Whether a call may run, and whether refusing it trips the breaker."""

    admitted: bool
    tripped: bool = False


def admit(seat_id: str) -> Verdict:
    """Count one call that emits for ``seat_id``, or refuse it past the limit."""
    if _limits.per_minute <= 0:
        return Verdict(True)
    now = _clock()
    with _lock:
        calls = _calls.setdefault(seat_id, deque())
        while calls and calls[0] <= now - WINDOW_SECONDS:
            calls.popleft()
        if len(calls) < _limits.per_minute:
            calls.append(now)
            return Verdict(True)
        return Verdict(False, _refused_in(seat_id, now))


def would_admit(seat_id: str) -> bool:
    """Whether ``admit`` would let a call through now, counting nothing (the dry
    run, CRADLE-DECISIONS.md #94)."""
    if _limits.per_minute <= 0:
        return True
    now = _clock()
    with _lock:
        recent = sum(1 for t in _calls.get(seat_id, ()) if t > now - WINDOW_SECONDS)
    return recent < _limits.per_minute


def _refused_in(seat_id: str, now: float) -> bool:
    """Note a refused minute; True when it is the breaker's — and start over."""
    minutes = _refused_minutes.setdefault(seat_id, deque())
    while minutes and minutes[0] <= int((now - BREAKER_WINDOW_SECONDS) // WINDOW_SECONDS):
        minutes.popleft()
    minute = int(now // WINDOW_SECONDS)
    if not minutes or minutes[-1] != minute:
        minutes.append(minute)
    if _limits.breaker > 0 and len(minutes) >= _limits.breaker:
        minutes.clear()
        return True
    return False


def breaker_reason() -> str:
    return (f"it raised events faster than its limit ({_limits.per_minute} a minute) in "
            f"{_limits.breaker} separate minutes within an hour")


def stop_seat(seat_id: str) -> None:
    """Trip the breaker: the seat's own stop switch, set by Cradle (``stopped_by``
    null), in a unit of its own — the refused call's is rolled back."""
    from agent.transactions import connection, unit_of_work

    with unit_of_work(), connection().cursor() as cur:
        cur.execute("UPDATE positions SET stopped_at = now(), stopped_by = NULL, "
                    "stop_reason = %s WHERE id = %s AND stopped_at IS NULL",
                    (breaker_reason(), uuid.UUID(seat_id)))
