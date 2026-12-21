"""Reading the authorization catalogs — capabilities, events, groups.

Principals have their own module, ``principals.py``.

Capabilities and events are the system's catalog, the same in every tenant.
Groups belong to a tenant, so a principal only ever sees its own tenant's —
another tenant's group reads as not found, never as forbidden, since confirming
it exists would itself be a disclosure.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent import paging
from agent.authz import Principal, requires
from agent.paging import Page, PageRequest
from agent.services.authz_admin._shared import tenant_of
from agent.services.errors import NotFound
from agent.transactions import connection, transactional

_BY_KEY = (("key", "text"),)
_BY_EVENT_KEY = (("e.key", "text"),)
_BY_NAME = (("g.name", "text"), ("g.id", "uuid"))


def _public(row: Any) -> dict[str, Any]:
    """A row without the sort-key columns ``paging.sort_keys`` added."""
    return {k: v for k, v in row.items() if not k.startswith("_k")}


def _contains(query: str | None, *columns: str) -> tuple[str, list[object]]:
    """``AND`` any of ``columns`` contains ``query``, case-insensitively — or nothing."""
    if not query or not query.strip():
        return "", []
    escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    condition = " OR ".join(f"{c} ILIKE %s" for c in columns)
    return f"AND ({condition}) ", [f"%{escaped}%"] * len(columns)


@requires("authz_capability:list", risk="read")
@transactional
def list_capabilities(principal: Principal, query: str | None = None,
                      page: PageRequest | None = None) -> Page:
    """Every capability the system has declared, retired ones included, a page at
    a time — optionally those whose key or description contains ``query``.

    Retired ones are listed because their grants still exist, and an
    administrator needs to see them to clean up."""
    page = page or PageRequest()
    where, params = _contains(query, "key", "description")
    rest, rest_params = paging.tail(_BY_KEY, page)
    with connection().cursor() as cur:
        cur.execute(
            "SELECT key, kind, module, function, risk_class, description, "  # nosec B608
            "retired_at IS NOT NULL AS retired" + paging.sort_keys(_BY_KEY)
            + " FROM system_functions WHERE TRUE " + where + rest, (*params, *rest_params))
        rows = cur.fetchall()
    return paging.page_of(rows, page, paging.row_key, _capability)


def _capability(r: Any) -> dict[str, Any]:
    return {"key": r["key"], "kind": r["kind"], "source": f"{r['module']}.{r['function']}",
            "risk_class": r["risk_class"], "description": r["description"],
            "retired": r["retired"]}


@requires("authz_event:list", risk="read")
@transactional
def list_events(principal: Principal, query: str | None = None,
                page: PageRequest | None = None) -> Page:
    """Every event type the system can emit — what a subscription may name — a
    page at a time, optionally those whose key or description contains ``query``."""
    page = page or PageRequest()
    where, params = _contains(query, "e.key", "e.description")
    rest, rest_params = paging.tail(_BY_EVENT_KEY, page)
    with connection().cursor() as cur:
        cur.execute(
            "SELECT e.key, f.key AS capability, e.description, "  # nosec B608
            "e.retired_at IS NOT NULL AS retired" + paging.sort_keys(_BY_EVENT_KEY)
            + " FROM system_events e LEFT JOIN system_functions f ON f.id = e.source_function_id"
            " WHERE TRUE " + where + rest, (*params, *rest_params))
        rows = cur.fetchall()
    return paging.page_of(rows, page, paging.row_key, _public)


@requires("authz_group:list", risk="read")
@transactional
def list_groups(principal: Principal, page: PageRequest | None = None) -> Page:
    """The caller's tenant's groups, a page at a time, each with its capabilities
    and member count."""
    page = page or PageRequest()
    rest, rest_params = paging.tail(_BY_NAME, page)
    with connection().cursor() as cur:
        cur.execute(
            "SELECT g.id, g.name, g.description, "
            "  (SELECT count(*) FROM principal_groups pg WHERE pg.group_id = g.id) AS members, "
            "  COALESCE((SELECT array_agg(DISTINCT f.key ORDER BY f.key) FROM group_grants gf "
            "            JOIN system_functions f ON f.id = gf.function_id "
            "            WHERE gf.group_id = g.id), '{}') AS capabilities, "
            "  COALESCE((SELECT array_agg(p.pattern ORDER BY p.pattern) "
            "            FROM group_capability_patterns p WHERE p.group_id = g.id), "
            "           '{}') AS patterns" + paging.sort_keys(_BY_NAME)  # nosec B608
            + " FROM groups g WHERE g.tenant_id IS NOT DISTINCT FROM %s" + rest,
            (tenant_of(principal), *rest_params),
        )
        rows = cur.fetchall()
    return paging.page_of(rows, page, paging.row_key, _group)


def _group(r: Any) -> dict[str, Any]:
    return {**_public(r), "id": str(r["id"]), "capabilities": list(r["capabilities"]),
            "patterns": list(r["patterns"])}


@requires("authz_group:read", risk="read", entity="group_id")
@transactional
def get_group(principal: Principal, group_id: str) -> dict[str, Any]:
    """One group: its capabilities, members and group-scope restrictions."""
    try:
        gid = uuid.UUID(group_id)
    except ValueError:
        raise NotFound("group", group_id) from None
    with connection().cursor() as cur:
        cur.execute(
            "SELECT id, name, description FROM groups "
            "WHERE id = %s AND tenant_id IS NOT DISTINCT FROM %s",
            (gid, tenant_of(principal)),
        )
        group = cur.fetchone()
        if group is None:
            raise NotFound("group", group_id)
        return {
            "id": str(group["id"]),
            "name": group["name"],
            "description": group["description"],
            "capabilities": _group_capabilities(cur, gid),
            "patterns": _group_patterns(cur, gid),
            "members": _group_members(cur, gid),
            "restrictions": _group_restrictions(cur, gid),
        }


def _group_capabilities(cur: Any, gid: uuid.UUID) -> list[dict[str, Any]]:
    """Each capability the group grants. ``pattern`` names the live pattern it
    comes from, or is None when it is granted explicitly."""
    cur.execute(
        "SELECT f.key, f.retired_at IS NOT NULL AS retired, "
        "  CASE WHEN bool_or(gf.pattern IS NULL) THEN NULL ELSE min(gf.pattern) END AS pattern "
        "FROM group_grants gf JOIN system_functions f ON f.id = gf.function_id "
        "WHERE gf.group_id = %s GROUP BY f.key, f.retired_at ORDER BY f.key",
        (gid,),
    )
    return [dict(r) for r in cur.fetchall()]


def _group_patterns(cur: Any, gid: uuid.UUID) -> list[str]:
    """The group's live patterns — '*' or '<resource>:*' (CRADLE-DECISIONS.md #68)."""
    cur.execute("SELECT pattern FROM group_capability_patterns WHERE group_id = %s "
                "ORDER BY pattern", (gid,))
    return [r["pattern"] for r in cur.fetchall()]


def _group_members(cur: Any, gid: uuid.UUID) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT p.id, p.kind, p.owner_id, COALESCE(u.email, o.email) AS email, pos.title "
        "FROM principal_groups pg JOIN principals p ON p.id = pg.principal_id "
        "LEFT JOIN users u ON u.id = p.id LEFT JOIN users o ON o.id = p.owner_id "
        "LEFT JOIN positions pos ON pos.id = p.id "
        "WHERE pg.group_id = %s ORDER BY email NULLS LAST, pos.title, p.id",
        (gid,),
    )
    return [{"id": str(r["id"]), "kind": r["kind"], "email": r["email"], "title": r["title"],
             "owner_id": None if r["owner_id"] is None else str(r["owner_id"])}
            for r in cur.fetchall()]


def _group_restrictions(cur: Any, gid: uuid.UUID) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT id, resource, denied_columns, row_predicate FROM data_restrictions "
        "WHERE scope = 'group' AND target_id = %s ORDER BY resource",
        (gid,),
    )
    return [{**dict(r), "id": str(r["id"])} for r in cur.fetchall()]
