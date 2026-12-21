"""Agents managing their own schedules in chat — platform tools, like ``ask_owner``.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §12 and CRADLE-DECISIONS.md #55, #56.

Every agent holds the ``org_schedule:*`` capabilities for its own seat
(``AGENT_SCHEDULING`` in ``agent/authz/decisions.py``), so every agent is offered
these four tools, whatever its project. Each tool's handler is the capability
itself; ``parameters`` is what the model sees and ``arguments`` turns that into
the capability's call. The seat is never a parameter: it is always the agent's
own, read from its principal, so the model cannot even name another — and the
service refuses another seat whatever reaches it.

They are always on — sent every turn, a few hundred tokens — because "remind me
at 16:00" must work the first time, not when discovery happens to surface a tool.
``AGENT_SCHEDULING=false`` takes the capabilities away from every agent, and
with them these tools; a manager can still delegate them to one agent.
"""

from __future__ import annotations

from typing import Any

from agent.authz import Principal
from agent.paging import MAX_LIMIT, PageRequest
from agent.services.org_schedules import (
    ScheduleChanges,
    ScheduleSpec,
    create_schedule,
    delete_schedule,
    list_schedules,
    update_schedule,
)
from agent.tools import CustomTool

_WHEN = {
    "rrule": {"type": "string", "description": (
        "When it repeats, as an RFC 5545 rule — e.g. FREQ=WEEKLY;BYDAY=MO;BYHOUR=8 for "
        "every Monday at 08:00, FREQ=MONTHLY;BYMONTHDAY=1;BYHOUR=9 for the 1st at 09:00. "
        "Give this or `at`, not both.")},
    "at": {"type": "string", "description": (
        "One time instead, ISO 8601 — e.g. 2026-10-09T16:00, read in `timezone`.")},
    "timezone": {"type": "string", "description": (
        "IANA time zone the times are in, e.g. Asia/Colombo. Leave it out for the "
        "organization's own zone, which your prompt names.")},
}
_INSTRUCTION = {"type": "string", "description": (
    "What to do when it runs, in plain words — what you will read when it is due.")}
_SCHEDULE_ID = {"type": "string", "description": "The schedule's id, from list_my_schedules."}


def _own_seat(principal: Principal) -> str:
    if principal.seat_id is None:
        raise ValueError("you hold no seat, so you have no schedules")
    return principal.seat_id


def _only(arguments: dict[str, Any], allowed: set[str]) -> dict[str, Any]:
    unknown = sorted(set(arguments) - allowed)
    if unknown:
        raise ValueError(f"unknown arguments: {', '.join(unknown)} — your schedules are "
                         "always your own, so a seat is never given")
    return arguments


def _create(principal: Principal, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _only(arguments, {"instruction", "rrule", "at", "timezone"})
    if not isinstance(args.get("instruction"), str):
        raise ValueError("instruction is required")
    return {"seat_id": _own_seat(principal), "spec": ScheduleSpec(
        instruction=args["instruction"], rrule=args.get("rrule"), at=args.get("at"),
        timezone=args.get("timezone"))}


def _list(principal: Principal, arguments: dict[str, Any]) -> dict[str, Any]:
    _only(arguments, set())
    return {"seat_id": _own_seat(principal), "page": PageRequest(limit=MAX_LIMIT)}


def _change(principal: Principal, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _only(arguments, {"schedule_id", "instruction", "rrule", "at", "timezone"})
    if not isinstance(args.get("schedule_id"), str):
        raise ValueError("schedule_id is required")
    return {"seat_id": _own_seat(principal), "schedule_id": args["schedule_id"],
            "changes": ScheduleChanges(instruction=args.get("instruction"),
                                       rrule=args.get("rrule"), at=args.get("at"),
                                       timezone=args.get("timezone"))}


def _delete(principal: Principal, arguments: dict[str, Any]) -> dict[str, Any]:
    args = _only(arguments, {"schedule_id"})
    if not isinstance(args.get("schedule_id"), str):
        raise ValueError("schedule_id is required")
    return {"seat_id": _own_seat(principal), "schedule_id": args["schedule_id"]}


SCHEDULE_TOOLS = [
    CustomTool(
        "schedule_my_work",
        "Have yourself do something later: at one time (`at`) or on a recurrence "
        "(`rrule`), in a time zone. You will be woken then with the instruction. The "
        "answer lists the next runs — tell the person them, in their time zone.",
        create_schedule,
        always_on=True,
        parameters={"type": "object", "properties": {"instruction": _INSTRUCTION, **_WHEN},
                    "required": ["instruction"]},
        arguments=_create,
    ),
    CustomTool(
        "list_my_schedules",
        "Your schedules, each with its id, what it does and its next runs.",
        list_schedules,
        always_on=True,
        parameters={"type": "object", "properties": {}, "required": []},
        arguments=_list,
    ),
    CustomTool(
        "change_my_schedule",
        "Change one of your schedules: what it does, or when (a new rule or time "
        "replaces the old one). List them first to find the id.",
        update_schedule,
        always_on=True,
        parameters={"type": "object", "properties": {
            "schedule_id": _SCHEDULE_ID, "instruction": _INSTRUCTION, **_WHEN},
            "required": ["schedule_id"]},
        arguments=_change,
    ),
    CustomTool(
        "delete_my_schedule",
        "Stop one of your schedules for good. List them first to find the id.",
        delete_schedule,
        always_on=True,
        parameters={"type": "object", "properties": {"schedule_id": _SCHEDULE_ID},
                    "required": ["schedule_id"]},
        arguments=_delete,
    ),
]
