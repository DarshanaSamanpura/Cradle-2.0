"""The case view — what happened to one case, and where it is now.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §9 and VIRTUAL-EMPLOYEES.md §5a.

One case — ``invoice:4471`` — read from the system, never from an agent's account:

* **history**: its journal entries, including those where it is a related case
  (an invoice's history continuing into its payment run);
* **refusals**: failed attempts on it, from the audit log;
* **items**: inbox items about it, open and decided, with their deadlines;
* **working now**: seats holding a live claim on it.

**Read like the record itself.** The caller needs a ``read``-class capability on
the case's resource, and if their permissions filter that resource's rows, the
record must pass the filter — loaded through the project's ``@case_record``.
Without a loader a row-filtered caller is refused: a case is never shown by
default. A related case whose resource the caller cannot read appears by its
resource only, never its id. Anything refused reads as not found.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from agent.authz import Principal, requires
from agent.authz.records import loader_for
from agent.services.errors import NotFound
from agent.services.process._scope import reads
from agent.transactions import connection, transactional


def _parse(case_ref: str) -> tuple[str, str]:
    resource, _, entity = case_ref.partition(":")
    if not resource or not entity:
        raise NotFound("case", case_ref)
    return resource, entity


def _require_visible(principal: Principal, case_ref: str) -> tuple[str, str]:
    resource, entity = _parse(case_ref)
    permissions = principal.permissions
    if not reads(permissions, resource):
        raise NotFound("case", case_ref)
    row_filter = None if permissions is None else permissions.filter_for(resource)
    if row_filter is not None:
        loader = loader_for(resource)
        record = None if loader is None else loader(connection(), entity)
        if record is None or not row_filter.admits(record):
            raise NotFound("case", case_ref)
    return resource, entity


def _shown(principal: Principal, related: list[str]) -> list[str]:
    return [ref if reads(principal.permissions, ref.split(":", 1)[0])
            else f"{ref.split(':', 1)[0]}:(not visible to you)" for ref in related]


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _history(cur: Any, principal: Principal, case_ref: str, tenant: str | None) -> list[Any]:
    cur.execute(
        "SELECT j.case_ref, j.related, j.capability, j.actor_kind, j.item_id, "
        "  j.approval_message, j.at, s.title AS seat, d.preauthorized_when_description AS rule, "
        "  u.email AS rule_set_by "
        "FROM case_journal j LEFT JOIN positions s ON s.id::text = j.seat_id "
        "LEFT JOIN preapproved_calls pc ON pc.correlation_id = j.correlation_id "
        "  AND pc.capability = j.capability AND pc.seat_id::text = j.seat_id "
        "LEFT JOIN delegations d ON d.id = pc.delegation_id "
        "LEFT JOIN users u ON u.id = d.preauthorized_by "
        "WHERE (j.case_ref = %s OR %s = ANY(j.related)) "
        "AND j.tenant_id IS NOT DISTINCT FROM %s ORDER BY j.at",
        (case_ref, case_ref, tenant))
    return [{"case": _shown(principal, [r["case_ref"]])[0],
             "related": _shown(principal, list(r["related"])),
             "capability": r["capability"], "seat": r["seat"], "actor_kind": r["actor_kind"],
             "item_id": r["item_id"], "approval_message": r["approval_message"],
             "preapproved_by": None if r["rule"] is None
             else {"rule": r["rule"], "set_by": r["rule_set_by"]},
             "at": _iso(r["at"])} for r in cur.fetchall()]


def _refusals(cur: Any, resource: str, entity: str, tenant: str | None) -> list[Any]:
    cur.execute("SELECT occurred_at, capability, actor_kind, failure FROM audit_log "
                "WHERE entity_type = %s AND entity_id = %s AND outcome = 'failed' "
                "AND tenant_id IS NOT DISTINCT FROM %s ORDER BY occurred_at",
                (resource, entity, tenant))
    return [{k: _iso(v) for k, v in r.items()} for r in cur.fetchall()]


def _items(cur: Any, case_ref: str, tenant: str | None) -> list[Any]:
    cur.execute("SELECT i.id, i.kind, i.title, i.state, i.deadline, s.title AS waiting_on "
                "FROM inbox_items i JOIN positions s ON s.id = i.addressed_to "
                "WHERE i.case_ref = %s AND i.tenant_id::text IS NOT DISTINCT FROM %s "
                "ORDER BY i.created_at", (case_ref, tenant))
    now = datetime.now(UTC)
    return [{"id": str(r["id"]), "kind": r["kind"], "title": r["title"], "state": r["state"],
             "waiting_on": r["waiting_on"], "deadline": _iso(r["deadline"]),
             "overdue": r["state"] == "open" and r["deadline"] < now} for r in cur.fetchall()]


def _working(cur: Any, case_ref: str, tenant: str | None) -> list[Any]:
    """Who is on the case: running now, or waiting — on a person (while that item is
    open) or on someone outside (until the time given, CRADLE-DECISIONS.md #69)."""
    cur.execute(
        "SELECT s.title, c.claimed_at, c.finished_at, c.waiting_until, c.waiting_reason, "
        "  c.waiting_item, CASE WHEN c.expires_at > now() THEN NULL "
        "    WHEN c.waiting_on = 'person' AND i.state = 'open' THEN 'person' "
        "    WHEN c.waiting_on = 'outside' AND c.waiting_until > now() THEN 'outside' "
        "  END AS waiting "
        "FROM work_claims c JOIN positions s ON s.id = c.seat_id "
        "LEFT JOIN inbox_items i ON i.id = c.waiting_item "
        "WHERE c.case_ref = %s AND s.tenant_id::text IS NOT DISTINCT FROM %s "
        "AND (c.expires_at > now() OR (c.waiting_on = 'person' AND i.state = 'open') "
        "     OR (c.waiting_on = 'outside' AND c.waiting_until > now()))",
        (case_ref, tenant))
    return [{"seat": r["title"], "since": _iso(r["claimed_at"] if r["waiting"] is None
                                               else r["finished_at"]),
             "waiting": r["waiting"],
             "waiting_item": None if r["waiting"] != "person" else str(r["waiting_item"]),
             "waiting_until": _iso(r["waiting_until"]) if r["waiting"] == "outside" else None,
             "waiting_reason": r["waiting_reason"] if r["waiting"] == "outside" else None}
            for r in cur.fetchall()]


@requires("org_process:read_case", risk="read")
@transactional
def get_case(principal: Principal, case_ref: str) -> dict[str, Any]:
    """One case's history, refusals and inbox items, and who is working on it now —
    as far as you may read the record it is about."""
    resource, entity = _require_visible(principal, case_ref)
    tenant = principal.tenant_id
    with connection().cursor() as cur:
        history = _history(cur, principal, case_ref, tenant)
        items = _items(cur, case_ref, tenant)
        result: dict[str, Any] = {"case": case_ref, "history": history,
                  "refusals": _refusals(cur, resource, entity, tenant),
                  "items": items, "working_now": _working(cur, case_ref, tenant)}
    result["where"] = {
        "last_step": history[-1]["capability"] if history else None,
        "waiting_on": sorted({i["waiting_on"] for i in items if i["state"] == "open"}),
    }
    return result
