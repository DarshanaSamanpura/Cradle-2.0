"""Reading the principal directory — who an administrator can administer.

Without it the member and restriction endpoints take principal ids nobody can
look up, and principal-scope restrictions can be created and deleted but never
seen. Principals belong to a tenant, so the same rule as groups applies: another
tenant's principal reads as not found, never as forbidden.

A human principal shares its id with its ``users`` row (AUTHORIZATION.md §3), so
the email is a join on id; an agent principal has no email of its own, and is
listed with its owner's. A position has no email: it is listed with its title and
found by it, so an administrator can bind a group to a seat. A person's implicit
seat is not on the chart and not listed.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent import paging
from agent.authz import Principal, requires
from agent.paging import Page, PageRequest
from agent.services.authz_admin._shared import parse_id, tenant_of
from agent.services.errors import NotFound
from agent.transactions import connection, transactional

_FROM = (
    "FROM principals p "
    "LEFT JOIN users u ON u.id = p.id "
    "LEFT JOIN users o ON o.id = p.owner_id "
    "LEFT JOIN positions pos ON pos.id = p.id "
    "WHERE p.tenant_id IS NOT DISTINCT FROM %s AND pos.implicit_for IS NULL "
)
_COLUMNS = (
    "SELECT p.id, p.kind, p.owner_id, COALESCE(u.email, o.email) AS email, pos.title, "
    "  COALESCE((SELECT array_agg(g.name ORDER BY g.name) FROM principal_groups pg "
    "            JOIN groups g ON g.id = pg.group_id WHERE pg.principal_id = p.id), "
    "           '{}') AS groups "
)
_SELECT = _COLUMNS + _FROM
# People by email, then positions (no email) by title — the order a picker reads.
_ORDER = (("COALESCE(u.email, o.email) IS NULL", "boolean"),
          ("COALESCE(u.email, o.email, '')", "text"),
          ("COALESCE(pos.title, '')", "text"),
          ("p.id", "uuid"))


def _like_prefix(query: str) -> str:
    """An email prefix as a LIKE pattern, with the caller's own wildcards escaped."""
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{escaped}%"


def _summary(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "kind": row["kind"],
        "email": row["email"],
        "title": row["title"],
        "owner_id": None if row["owner_id"] is None else str(row["owner_id"]),
        "groups": list(row["groups"]),
    }


@requires("authz_principal:list", risk="read")
@transactional
def list_principals(principal: Principal, query: str | None = None,
                    page: PageRequest | None = None) -> Page:
    """The caller's tenant's principals, a page at a time, optionally filtered by
    email prefix or by a word of a position's title — with how many match."""
    page = page or PageRequest()
    where, params = "", list[object]([tenant_of(principal)])
    if query and query.strip():
        where = "AND (COALESCE(u.email, o.email) ILIKE %s OR pos.title ILIKE %s) "
        params += [_like_prefix(query.strip()), "%" + _like_prefix(query.strip())]
    rest, rest_params = paging.tail(_ORDER, page)
    with connection().cursor() as cur:
        cur.execute(_COLUMNS[:-1] + paging.sort_keys(_ORDER) + " " + _FROM + where + rest,  # nosec B608
                    (*params, *rest_params))
        rows = cur.fetchall()
        cur.execute("SELECT count(*) AS n " + _FROM + where, params)  # nosec B608
        counted = cur.fetchone()
    total = 0 if counted is None else counted["n"]
    return {**paging.page_of(rows, page, paging.row_key, _summary), "total": total}


@requires("authz_principal:read", risk="read", entity="principal_id")
@transactional
def get_principal_detail(principal: Principal, principal_id: str) -> dict[str, Any]:
    """One principal: the groups it belongs to and its principal-scope restrictions."""
    pid = parse_id("principal", principal_id)
    with connection().cursor() as cur:
        cur.execute(_SELECT + "AND p.id = %s", (tenant_of(principal), pid))
        row = cur.fetchone()
        if row is None:
            raise NotFound("principal", principal_id)
        return {
            **_summary(row),
            "groups": _groups(cur, pid),
            "restrictions": _restrictions(cur, pid),
        }


def _groups(cur: Any, pid: uuid.UUID) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT g.id, g.name FROM principal_groups pg JOIN groups g ON g.id = pg.group_id "
        "WHERE pg.principal_id = %s ORDER BY g.name",
        (pid,),
    )
    return [{"id": str(r["id"]), "name": r["name"]} for r in cur.fetchall()]


def _restrictions(cur: Any, pid: uuid.UUID) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT id, resource, denied_columns, row_predicate FROM data_restrictions "
        "WHERE scope = 'principal' AND target_id = %s ORDER BY resource",
        (pid,),
    )
    return [{**dict(r), "id": str(r["id"])} for r in cur.fetchall()]
