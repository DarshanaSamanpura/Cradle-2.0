"""The administrator's buddy settings: switches, budgets, narrowing for a group.

DERIVED FROM CRADLE-DECISIONS.md #114 (B2, B3, Q3, Q4). Each setting is a row; each
change is audited like every capability and, where it decides who has a buddy or its
budget, brings the company's buddies in step at once (``buddies.reconcile``).
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.seats import buddies
from agent.services.authz_admin._shared import require_human, tenant_of
from agent.services.buddies._targets import live_capability, set_withheld, target
from agent.services.errors import Invalid
from agent.transactions import connection, transactional

MAX_CALLS = 100_000
COMPANY_TARGETS = {"chart": True, "outside": False}


@requires("org_buddy:switch", risk="write", audit_fields=("scope", "target_id", "on"))
@transactional
def set_buddy_switch(principal: Principal, scope: str, target_id: str,
                     on: bool | None) -> dict[str, Any]:
    """Switch buddies on or off for a group or one person — off pauses them, memory
    kept; on gives people off the chart one. A person's own switch beats their
    groups'. ``None`` removes the switch, back to the default."""
    require_human(principal)
    with connection().cursor() as cur:
        tid = target(cur, principal, scope, target_id)
        if on is None:
            cur.execute("DELETE FROM buddy_switches WHERE scope = %s AND target_id = %s",
                        (scope, tid))
        else:
            cur.execute(
                "INSERT INTO buddy_switches (tenant_id, scope, target_id, switched_on, set_by) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (scope, target_id) DO UPDATE SET "
                "switched_on = EXCLUDED.switched_on, set_by = EXCLUDED.set_by, set_at = now()",
                (tenant_of(principal), scope, tid, on, uuid.UUID(principal.id)))
        done = buddies.reconcile(cur, tenant_of(principal))
    return {"scope": scope, "target_id": target_id, "on": on,
            "opened": done.opened + done.reopened, "paused": done.paused,
            "resumed": done.resumed, "retired": done.retired}


@requires("org_buddy:budget", risk="write",
          audit_fields=("scope", "target_id", "calls_per_day"))
@transactional
def set_buddy_budget(principal: Principal, scope: str, target_id: str,
                     calls_per_day: int | None) -> dict[str, Any]:
    """Set the calls a day buddies may make: the company's default for people on the
    chart (``company``/``chart``) or off it (``company``/``outside``), a group's, or
    one person's. The most specific applies. ``None`` removes the figure."""
    require_human(principal)
    if calls_per_day is not None and not 0 <= calls_per_day <= MAX_CALLS:
        raise Invalid(f"calls a day is between 0 and {MAX_CALLS}")
    with connection().cursor() as cur:
        tid, on_chart = _budget_target(cur, principal, scope, target_id)
        cur.execute("DELETE FROM buddy_budgets WHERE tenant_id IS NOT DISTINCT FROM %s "
                    "AND scope = %s AND target_id IS NOT DISTINCT FROM %s "
                    "AND on_chart IS NOT DISTINCT FROM %s",
                    (tenant_of(principal), scope, tid, on_chart))
        if calls_per_day is not None:
            cur.execute(
                "INSERT INTO buddy_budgets (tenant_id, scope, target_id, on_chart, "
                "calls_per_day, set_by) VALUES (%s, %s, %s, %s, %s, %s)",
                (tenant_of(principal), scope, tid, on_chart, calls_per_day,
                 uuid.UUID(principal.id)))
        buddies.reconcile(cur, tenant_of(principal))
    return {"scope": scope, "target_id": target_id, "calls_per_day": calls_per_day}


def _budget_target(cur: Any, principal: Principal, scope: str, target_id: str,
                   ) -> tuple[uuid.UUID | None, bool | None]:
    if scope != "company":
        return target(cur, principal, scope, target_id), None
    if target_id not in COMPANY_TARGETS:
        raise Invalid("the company's default is for 'chart' or 'outside'")
    return None, COMPANY_TARGETS[target_id]


@requires("org_buddy:withhold_group", risk="write",
          audit_fields=("group_id", "capability", "withheld"))
@transactional
def withhold_for_group(principal: Principal, group_id: str, capability: str,
                       withheld: bool) -> dict[str, Any]:
    """Narrow the buddies of a group's people — and of the people holding a seat in
    it: they no longer use ``capability``, though their people still may.
    ``withheld=False`` gives it back."""
    require_human(principal)
    with connection().cursor() as cur:
        gid = target(cur, principal, "group", group_id)
        key = live_capability(cur, capability)
        set_withheld(cur, principal, ("group", gid, key), withheld)
    return {"group_id": group_id, "capability": capability, "withheld": withheld}

