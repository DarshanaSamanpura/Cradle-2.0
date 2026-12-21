"""Stopping and resuming agents — one seat you manage, or every agent in your tenant.

DERIVED FROM CRADLE-DECISIONS.md #92. The switches themselves, and where they are
checked, are ``agent/seats/control.py``. Each is undoable, so its risk is
``write``; each is audited and emitted like every capability. The seat switch
and the tenant switch are separate flags: resuming one never clears the other.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.services.agent_seats._manage import managed_agent_seat
from agent.services.authz_admin._shared import require_human
from agent.services.errors import Invalid, Refused
from agent.transactions import connection, transactional

MAX_REASON = 500


def _reason(reason: str) -> str:
    reason = reason.strip()
    if not reason:
        raise Invalid("say why — the agent and its owner read it")
    if len(reason) > MAX_REASON:
        raise Invalid(f"a reason is at most {MAX_REASON} characters")
    return reason


@requires("org_agent:stop", risk="write", entity="seat_id", audit_fields=("reason",))
@transactional
def stop_agent(principal: Principal, seat_id: str, reason: str) -> dict[str, Any]:
    """Stop an agent seat you manage: it starts no new work and its run going on
    ends at its next step, until you resume it. Nothing is deleted."""
    require_human(principal)
    why = _reason(reason)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "stop this agent seat")
        cur.execute("UPDATE positions SET stopped_at = now(), stopped_by = %s, stop_reason = %s "
                    "WHERE id = %s RETURNING stopped_at",
                    (uuid.UUID(principal.id), why, row["id"]))
        stamped = cur.fetchone()
    assert stamped is not None  # nosec B101 — the seat was just read under this transaction
    return {"seat_id": str(row["id"]), "stopped_at": stamped["stopped_at"].isoformat(),
            "reason": why}


@requires("org_agent:resume", risk="write", entity="seat_id")
@transactional
def resume_agent(principal: Principal, seat_id: str) -> dict[str, Any]:
    """Let a stopped agent seat you manage work again. A stop on your whole tenant
    still holds until that is resumed too."""
    require_human(principal)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "resume this agent seat")
        cur.execute("SELECT stopped_by_switch FROM positions WHERE id = %s", (row["id"],))
        if (cur.fetchone() or {}).get("stopped_by_switch"):
            raise Refused("an administrator switched this buddy off — only they can switch "
                          "it back on")
        cur.execute("UPDATE positions SET stopped_at = NULL, stopped_by = NULL, "
                    "stop_reason = NULL WHERE id = %s", (row["id"],))
    return {"seat_id": str(row["id"]), "stopped_at": None}


def _tenant(principal: Principal) -> uuid.UUID:
    require_human(principal)
    if principal.tenant_id is None:
        raise Invalid("you belong to no tenant: stop agent seats one at a time")
    return uuid.UUID(principal.tenant_id)


@requires("org_tenant:stop_agents", risk="write", audit_fields=("reason",))
@transactional
def stop_tenant_agents(principal: Principal, reason: str) -> dict[str, Any]:
    """Stop every agent in your tenant at once: none starts new work and runs going
    on end at their next step, until the tenant is resumed. People are not
    affected, and a seat stopped on its own stays stopped after the resume."""
    tenant, why = _tenant(principal), _reason(reason)
    with connection().cursor() as cur:
        cur.execute("UPDATE tenants SET agents_stopped_at = now(), agents_stopped_by = %s, "
                    "agents_stop_reason = %s WHERE id = %s RETURNING agents_stopped_at",
                    (uuid.UUID(principal.id), why, tenant))
        row = cur.fetchone()
    if row is None:
        raise Invalid("your tenant is not on record")
    return {"tenant_id": str(tenant), "stopped_at": row["agents_stopped_at"].isoformat(),
            "reason": why}


@requires("org_tenant:resume_agents", risk="write")
@transactional
def resume_tenant_agents(principal: Principal) -> dict[str, Any]:
    """Let the agents in your tenant work again — all but the seats stopped on
    their own, which stay stopped until each is resumed."""
    tenant = _tenant(principal)
    with connection().cursor() as cur:
        cur.execute("UPDATE tenants SET agents_stopped_at = NULL, agents_stopped_by = NULL, "
                    "agents_stop_reason = NULL WHERE id = %s", (tenant,))
    return {"tenant_id": str(tenant), "stopped_at": None}
