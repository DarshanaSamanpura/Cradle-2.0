"""One event type, in full — where it comes from and who may receive it.

Subscriptions are declared in code and live in each process (AUTHORIZATION.md
§7), so they cannot be listed here. What can be said is who *may* subscribe:
anyone holding the source capability, and what each granting group's
restrictions on the resource would strip from the body on delivery.
"""

from __future__ import annotations

from typing import Any

from agent.authz import Principal, requires
from agent.events.event import OUTCOMES
from agent.services.authz_admin._catalog import declaration_of, granting_groups
from agent.services.errors import NotFound
from agent.transactions import connection, transactional


@requires("authz_event:read", risk="read", entity="key")
@transactional
def get_event(principal: Principal, key: str) -> dict[str, Any]:
    """One event type: its source capability, what its body and the audit log carry, and who may subscribe."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT e.key, e.description, e.retired_at IS NOT NULL AS retired, "
            "  f.id AS fid, f.key AS source_key, f.kind, f.risk_class, "
            "  f.retired_at IS NOT NULL AS source_retired "
            "FROM system_events e LEFT JOIN system_functions f ON f.id = e.source_function_id "
            "WHERE e.key = %s",
            (key,),
        )
        row = cur.fetchone()
        if row is None:
            raise NotFound("event", key)
        resource, _, rest = key.partition(".")
        action, _, outcome = rest.partition(".")
        source = None if row["source_key"] is None else {
            "key": row["source_key"], "kind": row["kind"], "risk_class": row["risk_class"],
            "retired": row["source_retired"],
        }
        return {
            "key": key,
            "resource": resource,
            "action": action,
            "outcome": outcome,
            "description": row["description"],
            "retired": row["retired"],
            "source": source,
            "declaration": None if source is None or source["retired"]
            else declaration_of(source["key"]),
            "subscribable_by": [] if row["fid"] is None
            else granting_groups(cur, principal, row["fid"], resource),
            "paired": [f"{resource}.{action}.{o}" for o in OUTCOMES if o != outcome],
        }
