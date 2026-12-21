"""Creating, changing and deleting schedules."""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.seats import buddies, recurrence, screen_assistant
from agent.services.authz_admin._shared import parse_id, tenant_of
from agent.services.errors import NotFound, Refused
from agent.services.org_schedules._shared import (
    COLUMNS,
    ScheduleChanges,
    ScheduleSpec,
    instruction,
    limits,
    now,
    shaped,
    stored_when,
    target_seat,
    when,
)
from agent.transactions import connection, transactional


@requires("org_schedule:create", risk="write", entity_from_result="id",
          audit_fields=("seat_id", "instruction", "rrule", "at", "timezone"))
@transactional
def create_schedule(principal: Principal, seat_id: str, spec: ScheduleSpec) -> dict[str, Any]:
    """Have an agent seat do something at a time or on a recurrence. It runs with
    the authority the seat has when it runs; anything external or irreversible
    still asks a person."""
    text = instruction(spec.instruction)
    timing = when(spec.rrule, spec.at, spec.timezone)
    with connection().cursor() as cur:
        seat = target_seat(cur, principal, seat_id, "schedule work for that agent seat")
        screen_assistant.refuse(cur, seat, "schedule its work")
        buddies.refuse(cur, seat, "schedule its work")
        cur.execute("SELECT id FROM positions WHERE id = %s FOR UPDATE", (seat,))
        cur.execute("SELECT count(*) AS n FROM schedules WHERE seat_id = %s "
                    "AND deleted_at IS NULL AND next_run_at IS NOT NULL", (seat,))
        counted = cur.fetchone()
        if counted is not None and counted["n"] >= limits().max_per_seat:
            raise Refused(f"that agent seat already has {limits().max_per_seat} schedules — "
                          "delete one first")
        cur.execute(
            f"INSERT INTO schedules (id, seat_id, tenant_id, instruction, rrule, run_at, "  # nosec B608 — fixed column list
            f"timezone, starts_at, next_run_at, created_by) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING {COLUMNS}",
            (uuid.uuid4(), seat, tenant_of(principal), text, timing.rule, timing.at,
             timing.timezone, timing.starts or now(), recurrence.next_after(timing, now()),
             uuid.UUID(principal.id)))
        row = cur.fetchone()
    assert row is not None  # nosec B101 — INSERT … RETURNING
    return shaped(row)


def _locked(cur: Any, seat: uuid.UUID, schedule_id: str) -> Any:
    cur.execute(f"SELECT {COLUMNS} FROM schedules WHERE id = %s AND seat_id = %s "  # nosec B608 — fixed column list
                "AND deleted_at IS NULL FOR UPDATE",
                (parse_id("schedule", schedule_id), seat))
    row = cur.fetchone()
    if row is None:
        raise NotFound("schedule", schedule_id)
    return row


def _changed_when(row: Any, changes: ScheduleChanges) -> recurrence.When:
    if changes.rrule is not None or changes.at is not None:
        return when(changes.rrule, changes.at, changes.timezone or row["timezone"])
    current = stored_when(row)
    if changes.timezone is None:
        return current
    if current.at is not None:
        return when(None, current.at.isoformat(), changes.timezone)
    return when(current.rule, None, changes.timezone)


@requires("org_schedule:update", risk="write", entity="schedule_id",
          audit_fields=("instruction", "rrule", "at", "timezone"))
@transactional
def update_schedule(principal: Principal, seat_id: str, schedule_id: str,
                    changes: ScheduleChanges) -> dict[str, Any]:
    """Change what a schedule does or when. A new rule starts counting from now."""
    with connection().cursor() as cur:
        seat = target_seat(cur, principal, seat_id, "change that agent seat's schedules")
        row = _locked(cur, seat, schedule_id)
        timing = _changed_when(row, changes)
        text = row["instruction"] if changes.instruction is None else instruction(
            changes.instruction)
        starts = row["starts_at"] if timing.starts is None else timing.starts
        cur.execute(
            f"UPDATE schedules SET instruction = %s, rrule = %s, run_at = %s, timezone = %s, "  # nosec B608 — fixed column list
            f"starts_at = %s, next_run_at = %s, updated_at = now() WHERE id = %s "
            f"RETURNING {COLUMNS}",
            (text, timing.rule, timing.at, timing.timezone, starts,
             recurrence.next_after(timing, now()), row["id"]))
        updated = cur.fetchone()
    assert updated is not None  # nosec B101 — the row is locked
    return shaped(updated)


@requires("org_schedule:delete", risk="write", entity="schedule_id")
@transactional
def delete_schedule(principal: Principal, seat_id: str, schedule_id: str) -> None:
    """Stop a schedule for good. Its past runs stay in the history."""
    with connection().cursor() as cur:
        seat = target_seat(cur, principal, seat_id, "delete that agent seat's schedules")
        row = _locked(cur, seat, schedule_id)
        cur.execute("UPDATE schedules SET deleted_at = now(), deleted_by = %s, "
                    "next_run_at = NULL WHERE id = %s", (uuid.UUID(principal.id), row["id"]))
