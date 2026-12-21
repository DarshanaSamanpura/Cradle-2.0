"""Which seats a person's process views cover, and what they may read. Private.

A person acting in a seat sees the process of their own part of the chart: their
seat and everything beneath it. A person holding no seat sees their implicit
seat's agents — or, with none, the whole tenant (the bootstrap administrator).
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal
from agent.authz.capabilities import declarations
from agent.authz.permissions import Permissions
from agent.services.authz_admin._shared import tenant_of


def scope(cur: Any, principal: Principal) -> list[uuid.UUID]:
    """Live positions the caller's process views cover."""
    top: uuid.UUID | None = None
    if principal.seat_id is not None:
        top = uuid.UUID(principal.seat_id)
    else:
        cur.execute("SELECT id FROM positions WHERE implicit_for = %s AND retired_at IS NULL",
                    (uuid.UUID(principal.id),))
        row = cur.fetchone()
        top = None if row is None else uuid.UUID(str(row["id"]))
    if top is None:
        cur.execute("SELECT id FROM positions WHERE retired_at IS NULL "
                    "AND tenant_id IS NOT DISTINCT FROM %s", (tenant_of(principal),))
    else:
        cur.execute(
            "WITH RECURSIVE below(id) AS (SELECT %s::uuid UNION "
            "  SELECT p.id FROM positions p JOIN below ON p.reports_to = below.id "
            "  WHERE p.retired_at IS NULL) SELECT id FROM below", (top,))
    return [uuid.UUID(str(r["id"])) for r in cur.fetchall()]


def reads(permissions: Permissions | None, resource: str) -> bool:
    """Whether a ``read``-class capability on ``resource`` is held — the same test
    as hearing that resource's events (EVENT-DRIVEN-WORK.md §2)."""
    if permissions is None:
        return False
    specs = declarations()
    return any(key.split(":", 1)[0] == resource and (spec := specs.get(key)) is not None
               and spec.risk == "read" for key in permissions.capabilities)
