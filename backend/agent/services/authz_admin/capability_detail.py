"""One capability, in full — what an administrator needs before granting it.

The catalog row comes from ``system_functions``; how the capability was declared
(``entity``, ``entity_from_result``, ``audit_fields``) comes from the committed
``registry.json``, since the database does not store it (see
``agent/authz/registry.py``). A retired capability is no longer in that file, so
its declaration is reported as unknown rather than guessed.

The groups granting it are the caller's tenant's only, like every other read
here: another tenant's grants are not the caller's business.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.services.authz_admin._catalog import declaration_of, granting_groups
from agent.services.errors import NotFound
from agent.transactions import connection, transactional


@requires("authz_capability:read", risk="read", entity="key")
@transactional
def get_capability(principal: Principal, key: str) -> dict[str, Any]:
    """One capability: its declaration, events, the groups granting it, and its siblings."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT id, key, kind, module, function, risk_class, description, retired_at "
            "FROM system_functions WHERE key = %s",
            (key,),
        )
        row = cur.fetchone()
        if row is None:
            raise NotFound("capability", key)
        resource, _, action = key.partition(":")
        return {
            "key": key,
            "resource": resource,
            "action": action,
            "kind": row["kind"],
            "module": row["module"],
            "function": row["function"],
            "risk_class": row["risk_class"],
            "description": row["description"],
            "retired_at": None if row["retired_at"] is None else row["retired_at"].isoformat(),
            "declaration": None if row["retired_at"] is not None else declaration_of(key),
            "events": _events(cur, row["id"]),
            "granted_by": granting_groups(cur, principal, row["id"], resource),
            "same_resource": _same_resource(cur, key, resource),
        }


def _events(cur: Any, fid: uuid.UUID) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT key, description, retired_at IS NOT NULL AS retired FROM system_events "
        "WHERE source_function_id = %s ORDER BY key",
        (fid,),
    )
    return [dict(r) for r in cur.fetchall()]


def _same_resource(cur: Any, key: str, resource: str) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT key, risk_class, retired_at IS NOT NULL AS retired FROM system_functions "
        "WHERE split_part(key, ':', 1) = %s AND key <> %s ORDER BY key",
        (resource, key),
    )
    return [dict(r) for r in cur.fetchall()]
