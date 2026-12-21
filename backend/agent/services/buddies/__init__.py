"""Buddies — the administrator's switches, budgets and narrowing, and a person's own
buddy.

DERIVED FROM CRADLE-DECISIONS.md #114 and #116 (B2, B3, Q3–Q5). The seats themselves are
kept by ``agent/seats/buddies.py``; every change here runs its ``reconcile`` or is
read live by ``agent/authz/decisions.py``, so it takes effect on the next call.

* ``org_buddy:*`` — the administrator's: who has a buddy (switches, for a group or a
  person), its calls a day (the company's defaults, a group's, a person's) and what
  buddies do not use, for a group. Keys share the ``org_`` prefix, so the first
  administrator receives them through ``make authz-grant`` with the chart's.
* ``buddy:*`` — a person's own: reading their buddy and narrowing it (My access).
  ``make authz-grant`` gives them to the first administrator too; everyone else
  through a group.
"""

from __future__ import annotations

from agent.services.buddies.admin import (
    set_buddy_budget,
    set_buddy_switch,
    withhold_for_group,
)
from agent.services.buddies.own import (
    CHAT,
    NO_ACCESS,
    NO_BUDDY,
    chat_with_my_buddy,
    get_my_buddy,
    withhold_from_my_buddy,
)
from agent.services.buddies.queries import list_buddies, list_buddy_rules

__all__ = [
    "CHAT",
    "NO_ACCESS",
    "NO_BUDDY",
    "chat_with_my_buddy",
    "get_my_buddy",
    "list_buddies",
    "list_buddy_rules",
    "set_buddy_budget",
    "set_buddy_switch",
    "withhold_for_group",
    "withhold_from_my_buddy",
]
