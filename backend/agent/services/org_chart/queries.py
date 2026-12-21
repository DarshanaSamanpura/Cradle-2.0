"""Reading the chart.

The chart of a tenant is visible as a whole to whoever holds ``org_chart:read``:
knowing who reports to whom is what an organization chart is for. What a seat
may *do* is a separate question, answered by its groups.
"""

from __future__ import annotations

from typing import Any

from agent.authz import Principal, requires
from agent.services.authz_admin._shared import tenant_of
from agent.transactions import connection, transactional

_CHART = (
    "SELECT p.id, p.title, p.description, p.template_ref, p.reports_to, p.retired_at, "
    "  p.seat_type, p.layer, p.system_administrator, "
    "  COALESCE((SELECT json_agg(json_build_object("
    "      'id', h.holder_id, 'kind', hp.kind, 'email', u.email, 'since', h.since) "
    "      ORDER BY h.since) "
    "    FROM position_holders h JOIN principals hp ON hp.id = h.holder_id "
    "    LEFT JOIN users u ON u.id = h.holder_id "
    "    WHERE h.position_id = p.id AND h.until IS NULL), '[]'::json) AS holders "
    "FROM positions p WHERE p.tenant_id IS NOT DISTINCT FROM %s AND p.implicit_for IS NULL "
    "AND p.seat_kind IS DISTINCT FROM 'buddy' "  # beneath personal seats, never charted
)


def _with_cover(positions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds ``vacant`` and, for a vacant human seat, ``items_go_to``: the nearest
    occupied seat above, where its inbox items show (INBOX.md §7) — so a client
    shows it rather than working it out."""
    by_id = {p["id"]: p for p in positions}
    for p in positions:
        p["vacant"] = p["seat_type"] == "human" and not p["holders"] and p["retired_at"] is None
        p["items_go_to"] = None
        if not p["vacant"]:
            continue
        up = by_id.get(p["reports_to"] or "")
        while up is not None and (not up["holders"] or up["retired_at"] is not None):
            up = by_id.get(up["reports_to"] or "")
        if up is not None:
            p["items_go_to"] = {"id": up["id"], "title": up["title"]}
    return positions


def _position(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "title": row["title"],
        "description": row["description"],
        "template_ref": row["template_ref"],
        "reports_to": None if row["reports_to"] is None else str(row["reports_to"]),
        "retired_at": None if row["retired_at"] is None else row["retired_at"].isoformat(),
        "seat_type": row["seat_type"],
        "layer": row["layer"],
        "system_administrator": row["system_administrator"],
        "holders": [{"id": str(h["id"]), "kind": h["kind"], "email": h["email"],
                     "since": h["since"]}
                    for h in row["holders"]],
    }


@requires("org_chart:read", risk="read")
@transactional
def get_chart(principal: Principal, include_retired: bool = False) -> list[dict[str, Any]]:
    """Every position of the caller's tenant with its current holders, ordered by
    title. A flat list with ``reports_to``, so a client draws the tree its own way;
    a vacant seat says where its inbox items go."""
    sql = _CHART + ("" if include_retired else "AND p.retired_at IS NULL ") + "ORDER BY p.title"
    with connection().cursor() as cur:
        cur.execute(sql, (tenant_of(principal),))  # nosec B608
        return _with_cover([_position(row) for row in cur.fetchall()])
