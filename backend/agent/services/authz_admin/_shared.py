"""What every authorization write needs before it changes anything.

Tenant scoping, locking, reading a group's grant the way ``resolve`` would, and
the rule that only humans administer. Private to this package.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from agent.authz import Principal
from agent.authz.permissions import DENY_ALL, Permissions, Predicate, RestrictionError
from agent.services.authz_admin._reach import GroupGrant, shortfall
from agent.services.errors import NotFound, Refused

log = logging.getLogger(__name__)


def tenant_of(principal: Principal) -> uuid.UUID | None:
    return None if principal.tenant_id is None else uuid.UUID(principal.tenant_id)


def parse_id(what: str, value: str) -> uuid.UUID:
    """A malformed id is simply not found — the same answer as a missing one."""
    try:
        return uuid.UUID(value)
    except ValueError:
        raise NotFound(what, value) from None


def require_human(principal: Principal) -> None:
    """Only humans administer. An agent changing who may do what is the most
    valuable thing a prompt injection could achieve, and agent principals are
    outside this phase's scope."""
    if principal.kind != "human":
        raise Refused("only a human principal may administer authorization")


def locked_group(cur: Any, principal: Principal, group_id: str) -> uuid.UUID:
    """The caller's-tenant group, locked for this transaction so two
    administrators changing it cannot interleave their reach checks."""
    gid = parse_id("group", group_id)
    cur.execute(
        "SELECT id FROM groups WHERE id = %s AND tenant_id IS NOT DISTINCT FROM %s FOR UPDATE",
        (gid, tenant_of(principal)),
    )
    if cur.fetchone() is None:
        raise NotFound("group", group_id)
    return gid


def principal_in_tenant(cur: Any, principal: Principal, principal_id: str) -> uuid.UUID:
    """A principal in the caller's tenant — never across one, whatever the grants."""
    pid = parse_id("principal", principal_id)
    cur.execute("SELECT 1 FROM principals WHERE id = %s AND tenant_id IS NOT DISTINCT FROM %s",
                (pid, tenant_of(principal)))
    if cur.fetchone() is None:
        raise NotFound("principal", principal_id)
    return pid


def _predicate(raw: Any, gid: uuid.UUID) -> Predicate:
    if isinstance(raw, str):
        raw = json.loads(raw)
    try:
        return Predicate.from_json(raw)
    except RestrictionError:
        log.warning("group %s has an unreadable row predicate — read as deny-all", gid)
        return DENY_ALL


def group_grant(cur: Any, gid: uuid.UUID, *, excluding_restriction: uuid.UUID | None = None,
                ) -> GroupGrant:
    """What the group gives its members — live capabilities and restrictions,
    combined exactly as ``decisions.resolve`` combines them."""
    cur.execute(
        "SELECT f.key FROM group_grants gf JOIN system_functions f ON f.id = gf.function_id "
        "WHERE gf.group_id = %s AND f.retired_at IS NULL",
        (gid,),
    )
    capabilities = frozenset(r["key"] for r in cur.fetchall())
    cur.execute(
        "SELECT id, resource, denied_columns, row_predicate FROM data_restrictions "
        "WHERE scope = 'group' AND target_id = %s",
        (gid,),
    )
    denied: dict[str, frozenset[str]] = {}
    predicates: dict[str, tuple[Predicate, ...]] = {}
    for row in cur.fetchall():
        if row["id"] == excluding_restriction:
            continue
        resource = row["resource"]
        denied[resource] = denied.get(resource, frozenset()) | frozenset(row["denied_columns"])
        if row["row_predicate"] is not None:
            predicates[resource] = (*predicates.get(resource, ()),
                                    _predicate(row["row_predicate"], gid))
    return GroupGrant(capabilities, denied, predicates)


def member_grant(cur: Any, gid: uuid.UUID, member: uuid.UUID) -> GroupGrant:
    """What the group gives one member: the group's grant narrowed by the member's
    own principal-scope restrictions, which ``resolve`` applies on top of every
    group the member holds (``CRADLE-DECISIONS.md`` #81). Never wider than the group
    alone, so judging it lets nothing through that the group would not."""
    grant = group_grant(cur, gid)
    cur.execute(
        "SELECT resource, denied_columns, row_predicate FROM data_restrictions "
        "WHERE scope = 'principal' AND target_id = %s",
        (member,),
    )
    denied = dict(grant.denied)
    predicates = dict(grant.predicates)
    for row in cur.fetchall():
        resource = row["resource"]
        denied[resource] = denied.get(resource, frozenset()) | frozenset(row["denied_columns"])
        if row["row_predicate"] is not None:
            predicates[resource] = (*predicates.get(resource, ()),
                                    _predicate(row["row_predicate"], member))
    return GroupGrant(grant.capabilities, denied, predicates)


def require_within_reach(principal: Principal, grant: GroupGrant, action: str) -> None:
    reasons = shortfall(principal.permissions or Permissions(), grant)
    if reasons:
        raise Refused(f"cannot {action}: the group would be beyond your reach — "
                      + "; ".join(reasons))
