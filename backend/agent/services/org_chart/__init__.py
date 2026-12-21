"""The organization chart — positions, who reports to whom, and who holds them.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §2–§3 and CRADLE-DECISIONS.md #18.

Keys are prefixed ``org_`` so they cannot collide with a project's own domains:
``position`` is a plausible business resource (a trading position, a job
posting). Groups bind to a position through the existing
``authz_member:add`` — a position is a principal — so granting authority to a
seat needs nothing new here.

Every change is refused unless it falls beneath the caller's own seat
(``_chart.py``), and appointing someone also passes the group escalation rule.
"""

from __future__ import annotations

from agent.services.org_chart.holders import appoint_holder, end_holding
from agent.services.org_chart.people import find_people
from agent.services.org_chart.positions import (
    create_position,
    mark_system_administrator,
    move_position,
    rename_position,
    retire_position,
)
from agent.services.org_chart.queries import get_chart
from agent.services.org_chart.templates import get_template, import_template, list_templates

__all__ = [
    "appoint_holder",
    "create_position",
    "end_holding",
    "find_people",
    "get_chart",
    "get_template",
    "import_template",
    "list_templates",
    "mark_system_administrator",
    "move_position",
    "rename_position",
    "retire_position",
]
