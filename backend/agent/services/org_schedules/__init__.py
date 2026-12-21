"""Scheduled work — when an agent seat is woken without an event.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §12 and CRADLE-DECISIONS.md #55.

A schedule belongs to an agent seat: "every Monday at 08:00, email me how Colombo
did last week". It grants nothing — each run acts with the authority the seat has
then, through the gate, and anything external or irreversible still asks a
person. Managing schedules is agents' own work: every agent holds the four
``org_schedule:*`` capabilities for its own seat (``AGENT_SCHEDULING``). A person
manages the schedules of the agent seats they manage, through their groups.

Guards, since nobody approves an agent's schedule up front: its own seat only;
no recurrence more often than ``SCHEDULE_MIN_INTERVAL_MINUTES``; at most
``SCHEDULE_MAX_PER_SEAT`` per seat; rules limited to what cannot hang the
recurrence library (``agent/seats/recurrence.py``); and every schedule visible
to, changeable and deletable by the agent's person or manager.
"""

from __future__ import annotations

from agent.services.org_schedules._shared import (
    Limits,
    ScheduleChanges,
    ScheduleSpec,
    configure,
)
from agent.services.org_schedules.commands import (
    create_schedule,
    delete_schedule,
    update_schedule,
)
from agent.services.org_schedules.queries import list_schedules

__all__ = [
    "Limits",
    "ScheduleChanges",
    "ScheduleSpec",
    "configure",
    "create_schedule",
    "delete_schedule",
    "list_schedules",
    "update_schedule",
]
