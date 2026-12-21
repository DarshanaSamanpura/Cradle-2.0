"""Stop switches — one agent seat, or every agent in a tenant.

DERIVED FROM CRADLE-DECISIONS.md #92 (stage B, item 9 of Garage Desk's agents
review: one bad instruction must not spread, and a whole practice company must
be quietened at once).

Two flags, never one written through the other: ``positions.stopped_at`` stops a
seat, ``tenants.agents_stopped_at`` stops every agent seat in the tenant. A seat
works only while neither is set, and resuming one never clears the other — a
company resumed by an away monitor leaves alone a seat a person stopped by hand.

A stop is read from the database at every point an agent could start or go on
working — routing an event, sweeping a pile, firing a schedule, starting a queued
run, each model round, each tool call, each chat turn — so it holds within one
round. Nothing is retired or deleted: resuming puts everything back. People in
the tenant are never affected.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from agent import transactions
from agent.transactions import connection, transactional

#: Only agent seats that are not stopped, alone or with their tenant — for a
#: query over ``positions p``.
RUNNING = ("p.stopped_at IS NULL AND NOT EXISTS (SELECT 1 FROM tenants st "
           "WHERE st.id = p.tenant_id AND st.agents_stopped_at IS NOT NULL)")


@dataclass(frozen=True)
class Stop:
    """Why a seat may not work now."""

    scope: str  # "seat" or "tenant"
    reason: str
    by: str | None  # who stopped it; None when Cradle did (the event limit, #93)
    at: datetime


class AgentStopped(Exception):
    """A run asked for a model round with its seat stopped."""

    def __init__(self, stop: Stop) -> None:
        super().__init__(says(stop))
        self.stop = stop


def says(stop: Stop) -> str:
    """What the agent says when it is stopped."""
    who = stop.by or "Cradle"
    if stop.scope == "tenant":
        return (f"Every agent in this organization has been stopped by {who}: {stop.reason}. "
                "I cannot work until we are resumed.")
    return f"I have been stopped by {who}: {stop.reason}. I cannot work until I am resumed."


def stopped(seat_id: str) -> Stop | None:
    """The stop on this seat now — its own first — or None while it may work."""
    if not transactions.available():
        return None  # no database (single-fabric): no seats to stop
    return _read(seat_id)


@transactional
def _read(seat_id: str) -> Stop | None:
    with connection().cursor() as cur:
        cur.execute(
            "SELECT p.stopped_at, p.stop_reason, "
            "  (SELECT email FROM users WHERE id = p.stopped_by) AS seat_by, "
            "  t.agents_stopped_at, t.agents_stop_reason, "
            "  (SELECT email FROM users WHERE id = t.agents_stopped_by) AS tenant_by "
            "FROM positions p LEFT JOIN tenants t ON t.id = p.tenant_id WHERE p.id = %s",
            (uuid.UUID(seat_id),))
        row = cur.fetchone()
    if row is None:
        return None
    if row["stopped_at"] is not None:
        return Stop("seat", row["stop_reason"] or "", row["seat_by"], row["stopped_at"])
    if row["agents_stopped_at"] is not None:
        return Stop("tenant", row["agents_stop_reason"] or "", row["tenant_by"],
                    row["agents_stopped_at"])
    return None


def described(stop: Stop | None) -> dict[str, object] | None:
    """A stop as a screen shows it."""
    if stop is None:
        return None
    return {"scope": stop.scope, "reason": stop.reason, "by": stop.by,
            "at": stop.at.isoformat()}
