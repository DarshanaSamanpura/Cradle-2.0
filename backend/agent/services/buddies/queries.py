"""What an administrator sees of buddies: each person's, and the settings.

DERIVED FROM CRADLE-DECISIONS.md #114 (B2, Q4). Reads only; paged
(CRADLE-DECISIONS.md #78).
"""

from __future__ import annotations

from typing import Any

from agent import paging
from agent.authz import Principal, requires
from agent.paging import Page, PageRequest
from agent.services.authz_admin._shared import require_human, tenant_of
from agent.transactions import connection, transactional

_BY_EMAIL = (("COALESCE(u.email, '')", "text"), ("p.id", "uuid"))


@requires("org_buddy:list", risk="read")
@transactional
def list_buddies(principal: Principal, page: PageRequest | None = None) -> Page:
    """Every person of your tenant, a page at a time by email: whether they are on the
    chart, and their buddy — none, working or paused, and its calls a day."""
    require_human(principal)
    page = page or PageRequest()
    rest, rest_params = paging.tail(_BY_EMAIL, page)
    with connection().cursor() as cur:
        cur.execute(
            "SELECT p.id, u.email, "  # nosec B608 — fixed column list and paging tail
            "  EXISTS (SELECT 1 FROM position_holders h JOIN positions pos "
            "    ON pos.id = h.position_id WHERE h.holder_id = p.id AND h.until IS NULL "
            "    AND pos.retired_at IS NULL AND pos.seat_type = 'human' "
            "    AND pos.implicit_for IS NULL) AS on_chart, "
            "  b.id AS buddy, b.stopped_at, b.stopped_by_switch, "
            "  (SELECT cap FROM seat_budgets s WHERE s.seat_id = b.id AND s.metric = 'calls' "
            "   AND s.period = 'day') AS calls_per_day" + paging.sort_keys(_BY_EMAIL)
            + " FROM principals p LEFT JOIN users u ON u.id = p.id "
            "LEFT JOIN positions b ON b.buddy_for = p.id AND b.retired_at IS NULL "
            "WHERE p.kind = 'human' AND p.tenant_id IS NOT DISTINCT FROM %s" + rest,
            (tenant_of(principal), *rest_params))
        rows = cur.fetchall()
    return paging.page_of(rows, page, paging.row_key, _person)


def _person(row: Any) -> dict[str, Any]:
    state = ("none" if row["buddy"] is None
             else "paused" if row["stopped_at"] is not None else "working")
    return {"person_id": str(row["id"]), "email": row["email"], "on_chart": row["on_chart"],
            "buddy_id": None if row["buddy"] is None else str(row["buddy"]),
            "state": state,
            "switched_off_by_administrator": bool(row["stopped_by_switch"]),
            "calls_per_day": None if row["calls_per_day"] is None
            else int(row["calls_per_day"])}


@requires("org_buddy:list_rules", risk="read")
@transactional
def list_buddy_rules(principal: Principal, page: PageRequest | None = None) -> Page:
    """The buddy settings in your tenant, a page at a time: switches, calls-a-day
    figures, and what is withheld from a group's buddies — each with whom it is for."""
    require_human(principal)
    with connection().cursor() as cur:
        cur.execute(
            "SELECT 'switch' AS kind, r.scope, r.target_id, NULL::boolean AS on_chart, "
            "  r.switched_on::text AS value FROM buddy_switches r "
            "  WHERE r.tenant_id IS NOT DISTINCT FROM %(t)s "
            "UNION ALL SELECT 'budget', r.scope, r.target_id, r.on_chart, "
            "  r.calls_per_day::text FROM buddy_budgets r "
            "  WHERE r.tenant_id IS NOT DISTINCT FROM %(t)s "
            "UNION ALL SELECT 'withheld', r.scope, r.target_id, NULL, r.capability "
            "  FROM buddy_withheld r WHERE r.scope = 'group' "
            "  AND r.tenant_id IS NOT DISTINCT FROM %(t)s", {"t": tenant_of(principal)})
        rules = [_rule(r) for r in cur.fetchall()]
        _name_targets(cur, rules)
    rules.sort(key=_rule_key)
    return paging.page_list(rules, page or PageRequest(), _rule_key)


def _rule(row: Any) -> dict[str, Any]:
    target = ("chart" if row["on_chart"] else "outside") if row["scope"] == "company" \
        else str(row["target_id"])
    value: Any = row["value"]
    if row["kind"] == "switch":
        value = value == "true"
    elif row["kind"] == "budget":
        value = int(value)
    return {"kind": row["kind"], "scope": row["scope"], "target_id": target,
            "target_name": None, "value": value}


def _name_targets(cur: Any, rules: list[dict[str, Any]]) -> None:
    ids = [r["target_id"] for r in rules if r["scope"] in ("group", "person")]
    if not ids:
        return
    cur.execute("SELECT id::text AS id, name FROM groups WHERE id::text = ANY(%(i)s) "
                "UNION ALL SELECT id::text, email FROM users WHERE id::text = ANY(%(i)s)",
                {"i": ids})
    names = {r["id"]: r["name"] for r in cur.fetchall()}
    for rule in rules:
        rule["target_name"] = names.get(rule["target_id"])


def _rule_key(rule: Any) -> list[Any]:
    return [rule["kind"], rule["scope"], rule["target_id"], str(rule["value"])]
