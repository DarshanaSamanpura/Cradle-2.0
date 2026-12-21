"""Whom a buddy setting is for — a group or a person of the caller's tenant, and a
live capability. Private to this package."""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal
from agent.services.authz_admin._shared import locked_group, parse_id, tenant_of
from agent.services.errors import Invalid, NotFound

SCOPES = ("group", "person")


def target(cur: Any, principal: Principal, scope: str, target_id: str) -> uuid.UUID:
    """A group of the caller's tenant, or a person of it — never an agent or a seat."""
    if scope == "group":
        return locked_group(cur, principal, target_id)
    if scope != "person":
        raise Invalid(f"scope is one of {', '.join(SCOPES)}")
    pid = parse_id("person", target_id)
    cur.execute("SELECT 1 FROM principals WHERE id = %s AND kind = 'human' "
                "AND tenant_id IS NOT DISTINCT FROM %s", (pid, tenant_of(principal)))
    if cur.fetchone() is None:
        raise NotFound("person", target_id)
    return pid


def live_capability(cur: Any, capability: str) -> str:
    cur.execute("SELECT 1 FROM system_functions WHERE key = %s AND retired_at IS NULL",
                (capability,))
    if cur.fetchone() is None:
        raise NotFound("capability", capability)
    return capability


def set_withheld(cur: Any, principal: Principal, row: tuple[str, uuid.UUID, str],
                 withheld: bool) -> None:
    """Withhold ``(scope, target, capability)`` from buddies, or give it back."""
    scope, tid, capability = row
    if withheld:
        cur.execute(
            "INSERT INTO buddy_withheld (tenant_id, scope, target_id, capability, set_by) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (scope, target_id, capability) DO NOTHING",
            (tenant_of(principal), scope, tid, capability, uuid.UUID(principal.id)))
    else:
        cur.execute("DELETE FROM buddy_withheld WHERE scope = %s AND target_id = %s "
                    "AND capability = %s", (scope, tid, capability))
