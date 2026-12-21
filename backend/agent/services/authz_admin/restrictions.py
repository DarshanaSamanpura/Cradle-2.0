"""Column and row restrictions — added freely, lifted carefully.

DERIVED FROM docs/reference/AUTHORIZATION.md §3 ("The JSON restrictions") and
§6a ("Administration without escalation").

**Adding** a restriction only narrows access, so it needs the capability and a
target in your tenant, nothing more. It is validated with the very parser the
engine reads it with: a restriction the engine would read as deny-all is
rejected with the reason instead of stored, since a stored one would silently
hide everything from everyone it touches.

**Lifting** one widens access, so it passes the reach rule: a group restriction
may be removed only if the group stays within your reach without it, and a
principal restriction only by someone not restricted on that resource — nobody
lifts a restriction they are under themselves.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from psycopg.types.json import Jsonb

from agent.authz import Principal, requires
from agent.authz.permissions import Permissions, Predicate, RestrictionError
from agent.services.authz_admin._reach import unrestricted_on
from agent.services.authz_admin._shared import (
    group_grant,
    locked_group,
    parse_id,
    principal_in_tenant,
    require_human,
    require_within_reach,
    tenant_of,
)
from agent.services.errors import Invalid, NotFound, Refused
from agent.transactions import connection, transactional

_IDENTIFIER = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class RestrictionSpec:
    """One restriction, as an administrator writes it."""

    scope: Literal["group", "principal"]
    target_id: str
    resource: str
    denied_columns: Sequence[str] = field(default_factory=tuple)
    row_predicate: dict[str, Any] | None = None


def _validate(spec: RestrictionSpec) -> None:
    if not _IDENTIFIER.match(spec.resource):
        raise Invalid(f"resource {spec.resource!r} is not a plain resource name")
    bad = [c for c in spec.denied_columns if not _IDENTIFIER.match(c)]
    if bad:
        raise Invalid(f"not plain column names: {', '.join(map(repr, bad))}")
    if not spec.denied_columns and spec.row_predicate is None:
        raise Invalid("a restriction must deny columns, filter rows, or both")
    if spec.row_predicate is not None:
        try:
            Predicate.from_json(spec.row_predicate)
        except RestrictionError as err:
            raise Invalid(f"row predicate: {err}") from None


@requires("authz_restriction:create", risk="write", entity_from_result="id",
          audit_fields=("scope", "target_id", "resource", "denied_columns", "row_predicate"))
@transactional
def create_restriction(principal: Principal, spec: RestrictionSpec) -> dict[str, Any]:
    """Narrow a group's or a principal's access to one resource."""
    require_human(principal)
    _validate(spec)
    with connection().cursor() as cur:
        if spec.scope == "group":
            target = locked_group(cur, principal, spec.target_id)
        else:
            target = principal_in_tenant(cur, principal, spec.target_id)
        cur.execute(
            "INSERT INTO data_restrictions (id, scope, target_id, resource, denied_columns, "
            "row_predicate, tenant_id) VALUES (gen_random_uuid(), %s, %s, %s, %s, %s, %s) "
            "RETURNING id",
            (spec.scope, target, spec.resource, Jsonb(sorted(set(spec.denied_columns))),
             None if spec.row_predicate is None else Jsonb(spec.row_predicate),
             tenant_of(principal)),
        )
        row = cur.fetchone()
    assert row is not None
    return {"id": str(row["id"]), "scope": spec.scope, "target_id": spec.target_id,
            "resource": spec.resource, "denied_columns": sorted(set(spec.denied_columns)),
            "row_predicate": spec.row_predicate}


def _restriction(cur: Any, restriction_id: str) -> Any:
    rid = parse_id("restriction", restriction_id)
    cur.execute("SELECT id, scope, target_id, resource, denied_columns, row_predicate "
                "FROM data_restrictions WHERE id = %s", (rid,))
    row = cur.fetchone()
    if row is None:
        raise NotFound("restriction", restriction_id)
    return row


@requires("authz_restriction:delete", risk="write", entity="restriction_id",
          audit_fields=("scope", "target_id", "resource", "denied_columns", "row_predicate"))
@transactional
def delete_restriction(principal: Principal, restriction_id: str) -> dict[str, Any]:
    """Lift a restriction — only where that cannot widen anyone beyond your reach.

    Returns what was lifted, so the audit trail keeps it after the row is gone."""
    require_human(principal)
    with connection().cursor() as cur:
        row = _restriction(cur, restriction_id)
        target = str(row["target_id"])
        try:
            if row["scope"] == "group":
                gid = locked_group(cur, principal, target)
                require_within_reach(
                    principal, group_grant(cur, gid, excluding_restriction=row["id"]),
                    "lift this restriction",
                )
            else:
                principal_in_tenant(cur, principal, target)
                if not unrestricted_on(principal.permissions or Permissions(), row["resource"]):
                    raise Refused(f"cannot lift a restriction on {row['resource']}: you are "
                                  "restricted on it yourself")
        except NotFound:
            # Its target is outside the caller's tenant: so, to them, is the restriction.
            raise NotFound("restriction", restriction_id) from None
        cur.execute("DELETE FROM data_restrictions WHERE id = %s", (uuid.UUID(str(row["id"])),))
    return {"id": restriction_id, "scope": row["scope"], "target_id": str(row["target_id"]),
            "resource": row["resource"], "denied_columns": list(row["denied_columns"] or []),
            "row_predicate": row["row_predicate"]}
