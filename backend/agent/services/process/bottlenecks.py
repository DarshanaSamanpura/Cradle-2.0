"""The bottleneck view — how much work waits where, now.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §9.

Per subscribed pile in the caller's part of the chart: how many cases wait in it
(counted up to the sweep's batch, then "more"), how many are stuck past the
subscription's deadline, and the oldest. Per seat: open inbox items by kind, and
how many are past their deadline. Piles run as their seat, as the sweep runs
them, each in a savepoint so one failing pile only blanks its own row.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from agent import business_time
from agent.authz import Principal, requires
from agent.authz.decisions import resolve_subject
from agent.seats import piles
from agent.services.process._scope import scope
from agent.transactions import connection, transactional

log = logging.getLogger(__name__)

_COUNT_UP_TO = 100


def _pile_row(sub: Any) -> dict[str, Any]:
    function = piles.get(sub["pile"])
    row: dict[str, Any] = {"seat": sub["title"], "pile": sub["pile"], "waiting": None,
                           "more": False, "stuck": None, "oldest": None}
    if function is None:
        return row
    seat = Principal(id=str(sub["holder_id"]), kind="agent", owner_id=str(sub["seat_id"]),
                     tenant_id=None if sub["tenant_id"] is None else str(sub["tenant_id"]),
                     seat_id=str(sub["seat_id"])).with_permissions(
        resolve_subject(connection(), str(sub["seat_id"])))
    entries: list[Any] = []
    try:
        with connection().transaction():
            for entry in function(connection(), seat):
                entries.append(entry)
                if len(entries) > _COUNT_UP_TO:
                    break
    except Exception:  # noqa: BLE001 — a failing pile blanks only its own row
        log.exception("pile %s failed while counting", sub["pile"])
        return row
    since = [business_time.as_instant(s) for _, s in entries if s is not None]
    limit = sub["stuck_after_hours"]
    cutoff = None if limit is None else datetime.now(UTC) - timedelta(hours=limit)
    row.update(waiting=min(len(entries), _COUNT_UP_TO), more=len(entries) > _COUNT_UP_TO,
               stuck=None if cutoff is None else sum(s < cutoff for s in since),
               oldest=min(since).isoformat() if since else None)
    return row


@requires("org_process:read_bottlenecks", risk="read")
@transactional
def get_bottlenecks(principal: Principal) -> dict[str, Any]:
    """How much work waits in each pile of your part of the chart, how much is
    stuck, and how many inbox items wait on each seat."""
    with connection().cursor() as cur:
        seats = scope(cur, principal)
        cur.execute(
            "SELECT s.seat_id, s.pile, s.stuck_after_hours, p.title, p.tenant_id, h.holder_id "
            "FROM seat_subscriptions s JOIN positions p ON p.id = s.seat_id "
            "JOIN position_holders h ON h.position_id = s.seat_id AND h.until IS NULL "
            "WHERE s.retired_at IS NULL AND s.pile IS NOT NULL AND s.seat_id = ANY(%s) "
            "ORDER BY p.title, s.pile", (seats,))
        subscriptions = cur.fetchall()
        cur.execute(
            "SELECT s.title, i.kind, count(*) AS open, "
            "  count(*) FILTER (WHERE i.deadline < now()) AS overdue "
            "FROM inbox_items i JOIN positions s ON s.id = i.addressed_to "
            "WHERE i.state = 'open' AND i.addressed_to = ANY(%s) "
            "GROUP BY s.title, i.kind ORDER BY s.title, i.kind", (seats,))
        items = [dict(r) for r in cur.fetchall()]
    return {"piles": [_pile_row(sub) for sub in subscriptions], "items": items}
