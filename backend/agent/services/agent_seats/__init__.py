"""Agent seats — positions held by agents, and what is delegated to them.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §3–§4 and CRADLE-DECISIONS.md #13,
#19, #20.

Every agent is a Buddy holding a seat: a position of ``seat_type = 'agent'``
beneath a human seat, held by an agent principal. Its authority is live
delegation from the seat above, ``effective(parent) ∩ delegated``, resolved in
``agent/authz/decisions.py``. Only people create, delegate to, move or retire
agent seats; each refuses an agent caller.

Keys share the ``org_`` prefix with the chart, so the first administrator
receives them through ``make authz-grant`` like the rest of the chart.
"""

from __future__ import annotations

from agent.services.agent_seats.activity import agent_seat_activity, list_agent_runs
from agent.services.agent_seats.briefing import agent_seat_briefing
from agent.services.agent_seats.budgets import read_spend, set_budget, set_compute_at_cap
from agent.services.agent_seats.chat import chat_target
from agent.services.agent_seats.control import (
    resume_agent,
    resume_tenant_agents,
    stop_agent,
    stop_tenant_agents,
)
from agent.services.agent_seats.corrections import list_corrections, withdraw_correction
from agent.services.agent_seats.delegation import delegate, revoke_delegation
from agent.services.agent_seats.dry_run import dry_run
from agent.services.agent_seats.limits import set_delegation_condition, set_preauthorized
from agent.services.agent_seats.memory import draft_agent_memory, set_agent_memory
from agent.services.agent_seats.queries import get_agent_seat, list_agent_seats
from agent.services.agent_seats.seats import (
    create_agent_seat,
    move_agent_seat,
    preview_agent_seat_move,
    retire_agent_seat,
    set_agent_description,
    set_agent_layer,
    set_item_deadline,
)
from agent.services.agent_seats.setup import converse
from agent.services.agent_seats.subscriptions import subscribe, unsubscribe

__all__ = [
    "agent_seat_activity",
    "agent_seat_briefing",
    "chat_target",
    "converse",
    "create_agent_seat",
    "delegate",
    "draft_agent_memory",
    "dry_run",
    "get_agent_seat",
    "list_corrections",
    "list_agent_runs",
    "list_agent_seats",
    "move_agent_seat",
    "preview_agent_seat_move",
    "read_spend",
    "retire_agent_seat",
    "resume_agent",
    "resume_tenant_agents",
    "revoke_delegation",
    "set_budget",
    "set_compute_at_cap",
    "set_delegation_condition",
    "set_agent_description",
    "set_agent_layer",
    "set_agent_memory",
    "set_item_deadline",
    "subscribe",
    "unsubscribe",
    "withdraw_correction",
    "set_preauthorized",
    "stop_agent",
    "stop_tenant_agents",
]
