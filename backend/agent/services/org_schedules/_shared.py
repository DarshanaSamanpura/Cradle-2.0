"""What every schedule capability needs: whose seat, the limits, the shape of a
row. Private to this package."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from agent.authz import Principal
from agent.seats import recurrence
from agent.services.agent_seats._manage import agent_seat, managed_agent_seat
from agent.services.errors import Invalid, Refused

#: How many upcoming runs a schedule shows: what the person confirms by.
NEXT_RUNS = 3


@dataclass(frozen=True)
class Limits:
    """Set once at startup from settings (``configure``); these are the defaults."""

    min_interval_minutes: int = 15
    max_per_seat: int = 25
    default_timezone: str = "UTC"


_limits = Limits()


def configure(limits: Limits) -> None:
    global _limits
    _limits = limits


def limits() -> Limits:
    return _limits


@dataclass(frozen=True)
class ScheduleSpec:
    """A new schedule: what to do, and either a rule or one time."""

    instruction: str
    rrule: str | None = None
    at: str | None = None
    timezone: str | None = None


@dataclass(frozen=True)
class ScheduleChanges:
    """What to change. A new ``rrule`` or ``at`` replaces the old when entirely."""

    instruction: str | None = None
    rrule: str | None = None
    at: str | None = None
    timezone: str | None = None


def now() -> datetime:
    return datetime.now(UTC)


def target_seat(cur: Any, principal: Principal, seat_id: str, action: str) -> uuid.UUID:
    """The agent seat whose schedules the caller may manage. An agent manages its
    own and no other; a person, the agent seats they manage."""
    if principal.kind == "agent":
        if principal.seat_id != seat_id:
            raise Refused(f"cannot {action}: an agent manages only its own schedules")
        return uuid.UUID(str(agent_seat(cur, principal, seat_id)["id"]))
    return uuid.UUID(str(managed_agent_seat(cur, principal, seat_id, action)["id"]))


def instruction(text: str) -> str:
    cleaned = text.strip()
    if not cleaned or len(cleaned) > 2000:
        raise Invalid("an instruction says what to do, in at most 2000 characters")
    return cleaned


def when(rrule: str | None, at: str | None, timezone: str | None) -> recurrence.When:
    try:
        return recurrence.parse(rrule, at, timezone or _limits.default_timezone, now=now(),
                                min_interval_minutes=_limits.min_interval_minutes)
    except recurrence.InvalidRule as err:
        raise Invalid(str(err)) from None


def stored_when(row: Any) -> recurrence.When:
    return recurrence.When(timezone=row["timezone"], rule=row["rrule"], at=row["run_at"],
                           starts=row["starts_at"])


def shaped(row: Any) -> dict[str, Any]:
    """A schedule as a person reads it: the rule and the runs it will make."""
    spec = stored_when(row)
    upcoming = recurrence.occurrences(spec, now(), NEXT_RUNS) if row["next_run_at"] else []
    return {
        "id": str(row["id"]), "seat_id": str(row["seat_id"]),
        "instruction": row["instruction"], "rrule": row["rrule"],
        "at": None if row["run_at"] is None else row["run_at"].isoformat(),
        "timezone": row["timezone"], "description": recurrence.describe(spec),
        "next_runs": [moment.isoformat() for moment in upcoming],
        # The same runs in the schedule's own zone, so nobody converts by hand (#74).
        "next_runs_local": [moment.astimezone(recurrence.zone(row["timezone"])).isoformat()
                            for moment in upcoming],
        "last_run_at": None if row["last_run_at"] is None else row["last_run_at"].isoformat(),
        "created_by": str(row["created_by"]),
    }


COLUMNS = ("id, seat_id, instruction, rrule, run_at, timezone, starts_at, next_run_at, "
           "last_run_at, created_by")
