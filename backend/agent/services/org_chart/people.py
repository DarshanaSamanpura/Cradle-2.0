"""Finding a person to appoint (CRADLE-DECISIONS.md #79; the pilot's F38).

Appointing takes a person's id, and the directory that lists ids
(``authz_principal:list``) shows every principal's groups — more than a manager
who may appoint in their own part of the chart should see. ``org_holder:find``
shows only what choosing a person needs: the people of the caller's tenant,
their email and the positions they hold. Never their groups or restrictions,
never agents or positions themselves. Grant it with ``org_holder:appoint``.
"""

from __future__ import annotations

from typing import Any

from agent import paging
from agent.authz import Principal, requires
from agent.paging import Page, PageRequest
from agent.services.authz_admin._shared import require_human, tenant_of
from agent.services.errors import Refused
from agent.transactions import connection, transactional

_BY_EMAIL = (("u.email", "text"), ("p.id", "uuid"))


def _contains(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@requires("org_holder:find", risk="read")
@transactional
def find_people(principal: Principal, query: str | None = None,
                page: PageRequest | None = None) -> Page:
    """People of your tenant you could appoint to a position, a page at a time
    by email, optionally those whose email contains ``query`` — each with the
    positions they hold. Shows no groups."""
    require_human(principal)
    if principal.seat_id is None:
        raise Refused("act in a seat on the chart to appoint people to positions")
    page = page or PageRequest()
    where, params = "", list[object]([tenant_of(principal)])
    if query and query.strip():
        where, params = "AND u.email ILIKE %s ", [*params, _contains(query.strip())]
    rest, rest_params = paging.tail(_BY_EMAIL, page)
    with connection().cursor() as cur:
        cur.execute(
            "SELECT p.id, u.email, COALESCE((SELECT array_agg(pos.title ORDER BY pos.title) "  # nosec B608
            "  FROM position_holders h JOIN positions pos ON pos.id = h.position_id "
            "  WHERE h.holder_id = p.id AND h.until IS NULL AND pos.retired_at IS NULL "
            "  AND pos.implicit_for IS NULL), '{}') AS positions" + paging.sort_keys(_BY_EMAIL)
            + " FROM principals p JOIN users u ON u.id = p.id "
            "WHERE p.kind = 'human' AND p.tenant_id IS NOT DISTINCT FROM %s " + where + rest,
            (*params, *rest_params))
        rows = cur.fetchall()
    return paging.page_of(rows, page, paging.row_key, _person)


def _person(row: Any) -> dict[str, Any]:
    return {"id": str(row["id"]), "email": row["email"], "positions": list(row["positions"])}
