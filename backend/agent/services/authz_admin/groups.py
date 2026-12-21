"""Changing groups — creating them, granting into them, and who belongs.

DERIVED FROM docs/reference/AUTHORIZATION.md §6a ("Administration without
escalation").

Every change here is one capability, audited like any other, and every change
that could widen someone's access passes ``reach``: the group must stay within
what the administrator already has. Changes that only narrow access — revoking,
removing a member — pass it too, so an administrator cannot reshape a group
they could not have built, even downwards.
"""

from __future__ import annotations

from typing import Any

import psycopg

from agent.authz import Principal, requires
from agent.seats import buddies
from agent.services.authz_admin._shared import (
    group_grant,
    locked_group,
    member_grant,
    principal_in_tenant,
    require_human,
    require_within_reach,
    tenant_of,
)
from agent.services.errors import Conflict, NotFound, Refused
from agent.transactions import connection, transactional


def _named(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise Refused("a group needs a name")
    return cleaned


@requires("authz_group:create", risk="write", entity_from_result="id", audit_fields=("name",))
@transactional
def create_group(principal: Principal, name: str, description: str | None = None,
                 ) -> dict[str, Any]:
    """Create an empty group in the caller's tenant."""
    require_human(principal)
    conn = connection()
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "INSERT INTO groups (id, name, description, tenant_id) "
                "VALUES (gen_random_uuid(), %s, %s, %s) RETURNING id",
                (_named(name), description, tenant_of(principal)),
            )
            row = cur.fetchone()
    except psycopg.errors.UniqueViolation:
        raise Conflict(f"a group named {name.strip()!r} already exists") from None
    assert row is not None
    return {"id": str(row["id"]), "name": name.strip(), "description": description}


@requires("authz_group:update", risk="write", entity="group_id", audit_fields=("name",))
@transactional
def update_group(principal: Principal, group_id: str, *, name: str | None = None,
                 description: str | None = None) -> dict[str, Any]:
    """Rename a group or change its description. Access is untouched."""
    require_human(principal)
    conn = connection()
    with conn.cursor() as cur:
        gid = locked_group(cur, principal, group_id)
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "UPDATE groups SET name = COALESCE(%s, name), "
                "description = COALESCE(%s, description) WHERE id = %s "
                "RETURNING name, description",
                (None if name is None else _named(name), description, gid),
            )
            row = cur.fetchone()
    except psycopg.errors.UniqueViolation:
        raise Conflict(f"a group named {(name or '').strip()!r} already exists") from None
    assert row is not None
    return {"id": group_id, "name": row["name"], "description": row["description"]}


@requires("authz_group:delete", risk="irreversible", entity="group_id",
          audit_fields=("name", "capabilities", "members", "restrictions"))
@transactional
def delete_group(principal: Principal, group_id: str) -> dict[str, Any]:
    """Delete a group, its grants, memberships and restrictions. Only a group
    within reach: nobody dismantles a group they could not have built.

    Returns what went with it, so the audit trail keeps who had what."""
    require_human(principal)
    with connection().cursor() as cur:
        gid = locked_group(cur, principal, group_id)
        require_within_reach(principal, group_grant(cur, gid), "delete this group")
        gone = _what_goes_with(cur, gid)
        cur.execute("DELETE FROM data_restrictions WHERE scope = 'group' AND target_id = %s",
                    (gid,))
        cur.execute("DELETE FROM groups WHERE id = %s", (gid,))
    return {"id": group_id, **gone}


def _what_goes_with(cur: Any, gid: Any) -> dict[str, Any]:
    cur.execute("SELECT name FROM groups WHERE id = %s", (gid,))
    row = cur.fetchone()
    cur.execute("SELECT DISTINCT f.key FROM group_grants gf "
                "JOIN system_functions f ON f.id = gf.function_id "
                "WHERE gf.group_id = %s ORDER BY f.key", (gid,))
    capabilities = [r["key"] for r in cur.fetchall()]
    cur.execute("SELECT pattern FROM group_capability_patterns WHERE group_id = %s "
                "ORDER BY pattern", (gid,))
    patterns = [r["pattern"] for r in cur.fetchall()]
    cur.execute("SELECT principal_id FROM principal_groups WHERE group_id = %s ORDER BY principal_id",
                (gid,))
    members = [str(r["principal_id"]) for r in cur.fetchall()]
    cur.execute("SELECT resource, denied_columns, row_predicate FROM data_restrictions "
                "WHERE scope = 'group' AND target_id = %s ORDER BY resource", (gid,))
    restrictions = [dict(r) for r in cur.fetchall()]
    return {"name": None if row is None else row["name"], "capabilities": capabilities,
            "patterns": patterns, "members": members, "restrictions": restrictions}


def _is_pattern(capability: str) -> bool:
    """'*' or '<resource>:*' — a live pattern rather than one capability."""
    return capability == "*" or capability.endswith(":*")


def _covering_pattern(cur: Any, gid: Any, key: str) -> str | None:
    cur.execute("SELECT pattern FROM group_capability_patterns WHERE group_id = %s "
                "AND (pattern = '*' OR pattern = split_part(%s, ':', 1) || ':*') "
                "ORDER BY pattern LIMIT 1", (gid, key))
    row = cur.fetchone()
    return None if row is None else str(row["pattern"])


def _live_capability(cur: Any, key: str) -> Any:
    cur.execute("SELECT id, retired_at IS NOT NULL AS retired FROM system_functions "
                "WHERE key = %s", (key,))
    row = cur.fetchone()
    if row is None:
        raise NotFound("capability", key)
    return row


@requires("authz_grant:add", risk="write", entity="group_id", audit_fields=("capability",))
@transactional
def grant_capability(principal: Principal, group_id: str, capability: str) -> dict[str, str]:
    """Grant a capability to a group — only one you hold, and only if the group
    stays within your reach once it has it."""
    require_human(principal)
    if _is_pattern(capability):
        raise Refused(f"{capability!r} is a pattern: a group is given every capability, or a "
                      "resource's, only by an operator with make authz-grant")
    with connection().cursor() as cur:
        gid = locked_group(cur, principal, group_id)
        row = _live_capability(cur, capability)
        if row["retired"]:
            raise Refused(f"{capability} is retired and cannot be granted")
        require_within_reach(principal, group_grant(cur, gid).with_capability(capability),
                             f"grant {capability}")
        cur.execute("INSERT INTO group_functions VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (gid, row["id"]))
    return {"group_id": group_id, "capability": capability}


@requires("authz_grant:remove", risk="write", entity="group_id", audit_fields=("capability",))
@transactional
def revoke_capability(principal: Principal, group_id: str, capability: str) -> dict[str, str]:
    """Revoke a capability from a group — within reach, like granting. Given a
    pattern ('*', 'invoice:*'), remove that pattern: the group then holds only
    what it was granted explicitly. A capability a pattern still covers cannot be
    revoked on its own — remove the pattern."""
    require_human(principal)
    with connection().cursor() as cur:
        gid = locked_group(cur, principal, group_id)
        require_within_reach(principal, group_grant(cur, gid), f"revoke {capability}")
        if _is_pattern(capability):
            cur.execute("DELETE FROM group_capability_patterns WHERE group_id = %s "
                        "AND pattern = %s", (gid, capability))
            if cur.rowcount == 0:
                raise NotFound("pattern", capability)
            return {"group_id": group_id, "capability": capability}
        row = _live_capability(cur, capability)
        covering = _covering_pattern(cur, gid, capability)
        if covering is not None:
            raise Refused(f"{capability} comes with this group's {covering!r} — remove that "
                          "pattern to take it away")
        cur.execute("DELETE FROM group_functions WHERE group_id = %s AND function_id = %s",
                    (gid, row["id"]))
    return {"group_id": group_id, "capability": capability}


@requires("authz_member:add", risk="write", entity="group_id", audit_fields=("member_id",))
@transactional
def add_member(principal: Principal, group_id: str, member_id: str) -> dict[str, str]:
    """Add a principal of your tenant — yourself included — to a group within reach."""
    require_human(principal)
    with connection().cursor() as cur:
        gid = locked_group(cur, principal, group_id)
        pid = principal_in_tenant(cur, principal, member_id)
        require_within_reach(principal, member_grant(cur, gid, pid), "add a member")
        cur.execute("INSERT INTO principal_groups VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (pid, gid))
        buddies.reconcile(cur, tenant_of(principal))  # a group's switch or budget may apply
    return {"group_id": group_id, "member_id": member_id}


@requires("authz_member:remove", risk="write", entity="group_id", audit_fields=("member_id",))
@transactional
def remove_member(principal: Principal, group_id: str, member_id: str) -> dict[str, str]:
    """Remove a principal from a group within reach."""
    require_human(principal)
    with connection().cursor() as cur:
        gid = locked_group(cur, principal, group_id)
        pid = principal_in_tenant(cur, principal, member_id)
        require_within_reach(principal, group_grant(cur, gid), "remove a member")
        cur.execute("DELETE FROM principal_groups WHERE principal_id = %s AND group_id = %s",
                    (pid, gid))
        buddies.reconcile(cur, tenant_of(principal))
    return {"group_id": group_id, "member_id": member_id}
