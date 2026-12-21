"""An agent seat's briefing: the sections every turn of it carries.

DERIVED FROM CRADLE-DECISIONS.md #86, #87, #97 and #106. One function, so what the agent
reads (``agent/runtime/seat_context.py``) and what its manager is shown
(``GET /api/org/agents/{seat_id}/briefing``) cannot drift apart.
"""

from __future__ import annotations

from agent.authz.capabilities import capability_of
from agent.authz.principal import Principal
from agent.seats import lessons, memory
from agent.seats.authority import describe_authority
from agent.seats.open_loops import NOTHING, describe_open_loops
from agent.tools import CustomTool


def briefing(principal: Principal, tools: list[CustomTool],
             case_ref: str | None = None) -> dict[str, str]:
    """``authority``, ``open_loops``, ``lessons`` and ``memory`` — its memory
    instructions — for ``principal`` acting in its seat, the loops of ``case_ref`` — the case a run was woken for — first."""
    seat = principal.seat_id
    names = {spec.key: tool.name for tool in tools
             if (spec := capability_of(tool.handler)) is not None}
    return {"authority": describe_authority(principal, tools),
            "open_loops": NOTHING if seat is None else describe_open_loops(seat, case_ref),
            "lessons": lessons.NOTHING if seat is None
            else lessons.describe_lessons(seat, names),
            "memory": memory.NONE_AGREED if seat is None else memory.describe_memory(seat)}
