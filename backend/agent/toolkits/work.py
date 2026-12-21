"""An agent saying it is waiting on someone outside — a platform tool, like ``ask_owner``.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §7 and CRADLE-DECISIONS.md #69.

Every agent holds ``seat_work:wait``, so every agent is offered this tool. The case
defaults to the one the run was woken for (``agent/seats/context.py``); the
service refuses any case the seat is not working on now. Waiting on a person needs
no tool: Cradle records that itself when a run leaves an open inbox item.
"""

from __future__ import annotations

from typing import Any

from agent.authz import Principal
from agent.seats.context import current_case
from agent.services.seat_work import MAX_WAIT_HOURS, wait_for_outside
from agent.tools import CustomTool


def _wait(principal: Principal, arguments: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(arguments) - {"case_ref", "reason", "hours"})
    if unknown:
        raise ValueError(f"unknown arguments: {', '.join(unknown)}")
    case_ref = arguments.get("case_ref") or current_case()
    if not case_ref:
        raise ValueError("there is no case to wait on — this is only for a case you were "
                         "woken for")
    return {"case_ref": case_ref, "reason": arguments.get("reason", ""),
            "hours": arguments.get("hours")}


WORK_TOOLS = [
    CustomTool(
        "wait_for_outside_reply",
        "When you have done your part and the case now waits on someone outside the "
        "system — a supplier you emailed, a customer who will call back — say so, and "
        "for how long. You will not be woken for this case again until then, unless "
        "something new happens on it. Do not use it when you asked your owner: that "
        "wait is recorded for you.",
        wait_for_outside,
        always_on=True,
        parameters={"type": "object", "properties": {
            "reason": {"type": "string", "description": "Who you are waiting on, and for what."},
            "hours": {"type": "integer", "minimum": 1, "maximum": MAX_WAIT_HOURS,
                      "description": "How long to wait before looking again."},
            "case_ref": {"type": "string", "description": (
                "The case, e.g. purchase_order:2e49737d… — leave out for the one you "
                "were woken for.")},
        }, "required": ["reason", "hours"]},
        arguments=_wait,
    ),
]
