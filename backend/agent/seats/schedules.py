"""Firing schedules — a due schedule wakes its agent seat, once.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §12 and CRADLE-DECISIONS.md #55.

A job on the job runner. Each tick it takes the due schedules of live agent
seats that have a holder — ``FOR UPDATE SKIP LOCKED``, so two backends ticking
at once never take the same one — advances each to its next run, commits, and
only then queues a wake-up on the seat runtime: the same queue, workers, claims
and handler as event-driven work. The case is ``org_schedule:<id>``, so a run of
a schedule still going when its next occurrence comes due claims the case first
and that occurrence is skipped rather than run twice at once.

**Missed runs fire once.** A backend down over several occurrences wakes the
agent once when it returns, and the schedule moves to its next run after now —
never a burst of catch-up runs. A seat with no holder keeps its due schedule
until someone holds it again; a retired seat's schedules never fire.

Nothing here grants anything: the agent acts with the seat's authority at the
moment it runs, through the gate, and every external or irreversible call still
asks a person. A full wake-up queue drops that run and logs it — the next
occurrence still comes.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from agent.seats import control, recurrence
from agent.seats.runtime import SeatRuntime, Wake
from agent.transactions import connection, transactional

log = logging.getLogger(__name__)

#: The ``event_key`` of a scheduled wake-up — a handler tells it from an event's.
SCHEDULE_DUE = "schedule.due"
#: Each schedule's case: its runs, claims and the agent's history are keyed by it.
CASE_PREFIX = "org_schedule"


@dataclass(frozen=True)
class _Due:
    schedule_id: str
    seat_id: str
    agent_id: str


@dataclass(frozen=True)
class ScheduledWork:
    """What a handler needs to do a scheduled run: the instruction, and when it
    was due, in the schedule's time zone."""

    instruction: str
    timezone: str
    due_at: datetime | None


def _next(row: dict[str, object], now: datetime) -> datetime | None:
    """The run after this one: a one-off is spent once it has fired."""
    if row["run_at"] is not None:
        return None
    when = recurrence.When(timezone=str(row["timezone"]), rule=row["rrule"],  # type: ignore[arg-type]
                           at=row["run_at"], starts=row["starts_at"])  # type: ignore[arg-type]
    try:
        return recurrence.next_after(when, now)
    except recurrence.InvalidRule:
        log.exception("schedule %s no longer reads — stopped", row["id"])
        return None


@transactional
def _take_due(batch: int) -> list[_Due]:
    """The due schedules, each moved on to its next run. Committed before any
    wake-up is queued, so a rolled-back tick wakes nobody. A stopped seat's stay
    due, and fire once when it is resumed (#92)."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT s.id, s.seat_id, s.rrule, s.run_at, s.timezone, s.starts_at, s.next_run_at, "
            "  h.holder_id FROM schedules s "
            "JOIN positions p ON p.id = s.seat_id AND p.retired_at IS NULL "
            "  AND p.seat_type = 'agent' AND " + control.RUNNING + " "  # nosec B608 — fixed text
            "JOIN position_holders h ON h.position_id = s.seat_id AND h.until IS NULL "
            "WHERE s.deleted_at IS NULL AND s.next_run_at <= now() "
            "ORDER BY s.next_run_at LIMIT %s FOR UPDATE OF s SKIP LOCKED", (batch,))
        rows = cur.fetchall()
        now = datetime.now(UTC)
        due: list[_Due] = []
        for row in rows:
            cur.execute("UPDATE schedules SET next_run_at = %s, last_run_at = %s WHERE id = %s",
                        (_next(row, now), row["next_run_at"], row["id"]))
            due.append(_Due(str(row["id"]), str(row["seat_id"]), str(row["holder_id"])))
        return due


def fire_due(runtime: SeatRuntime, *, batch: int = 100) -> int:
    """One tick: wake every due schedule's agent. Returns how many were queued."""
    woke = 0
    for due in _take_due(batch):
        wake = Wake(due.seat_id, due.agent_id, SCHEDULE_DUE, f"{CASE_PREFIX}:{due.schedule_id}",
                    due.schedule_id, str(uuid.uuid4()))
        if runtime.enqueue(wake):
            woke += 1
    return woke


@transactional
def scheduled_work(seat_id: str, schedule_id: str) -> ScheduledWork | None:
    """The live schedule's instruction for the seat it belongs to — a system read
    for the runtime, like the seat profile; None once it is deleted."""
    with connection().cursor() as cur:
        cur.execute("SELECT instruction, timezone, last_run_at FROM schedules WHERE id = %s "
                    "AND seat_id = %s AND deleted_at IS NULL",
                    (uuid.UUID(schedule_id), uuid.UUID(seat_id)))
        row = cur.fetchone()
    if row is None:
        return None
    return ScheduledWork(row["instruction"], row["timezone"], row["last_run_at"])
