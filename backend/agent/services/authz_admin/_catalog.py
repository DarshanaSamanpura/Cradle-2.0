"""Lookups shared by the capability and event detail reads.

Private: these are helpers inside capabilities, not capabilities themselves.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, registry
from agent.services.authz_admin._shared import tenant_of


def declaration_of(key: str) -> dict[str, Any] | None:
    """How ``key`` was declared, from the committed registry — None once it is
    no longer in the file, since the database does not store it."""
    declared = {c.key: c for c in registry.load()[0]}.get(key)
    if declared is None:
        return None
    return {
        "entity": declared.entity,
        "entity_from_result": declared.entity_from_result,
        "audit_fields": list(declared.audit_fields),
        "preauthorizable": declared.preauthorizable,
        "outside": declared.outside,
    }


def granting_groups(cur: Any, principal: Principal, fid: uuid.UUID,
                    resource: str) -> list[dict[str, Any]]:
    """The caller's tenant's groups granting capability ``fid``, each with its
    restrictions on ``resource`` — what members of that group still do not see."""
    cur.execute(
        "SELECT DISTINCT g.id, g.name, "
        "  (SELECT count(*) FROM principal_groups pg WHERE pg.group_id = g.id) AS members "
        "FROM group_grants gf JOIN groups g ON g.id = gf.group_id "
        "WHERE gf.function_id = %s AND g.tenant_id IS NOT DISTINCT FROM %s ORDER BY g.name",
        (fid, tenant_of(principal)),
    )
    groups = cur.fetchall()
    out = []
    for g in groups:
        cur.execute(
            "SELECT id, denied_columns, row_predicate FROM data_restrictions "
            "WHERE scope = 'group' AND target_id = %s AND resource = %s ORDER BY id",
            (g["id"], resource),
        )
        restrictions = [{**dict(r), "id": str(r["id"])} for r in cur.fetchall()]
        out.append({"id": str(g["id"]), "name": g["name"], "members": g["members"],
                    "restrictions": restrictions})
    return out
