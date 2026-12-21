"""Budget warnings — the job that tells an owner their agent is nearly out.

DERIVED FROM docs/reference/INBOX.md §8 and CRADLE-DECISIONS.md #25.

Run by the job runner, as the system. For every budget whose spend this period
has reached its warning threshold, it raises one ``budget`` item for the seat
above, once per budget and period: ``budget_alerts``' primary key decides which
replica's job raises it, and the others insert nothing. The stop at the cap is
the gate's (``BudgetExhausted``); this only warns ahead of it.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz.ledger import ADJECTIVE, period_starts
from agent.services.inbox._items import NewItem, open_item
from agent.transactions import connection, transactional

_DUE = (
    "SELECT b.seat_id, b.metric, b.period, b.cap, l.amount, s.title, s.reports_to, "
    "  s.tenant_id, s.item_deadline_hours, l.period_start "
    "FROM seat_budgets b "
    "JOIN seat_ledger l ON l.seat_id = b.seat_id AND l.metric = b.metric "
    "  AND l.period = b.period "
    "JOIN positions s ON s.id = b.seat_id "
    "WHERE s.retired_at IS NULL AND l.amount >= b.warn_at * b.cap AND l.amount < b.cap "
    "AND ((l.period = 'day' AND l.period_start = %s) OR (l.period = 'week' "
    "  AND l.period_start = %s) OR (l.period = 'month' AND l.period_start = %s))"
)


@transactional
def raise_budget_warnings() -> int:
    """Raise the warnings that are due and not yet raised. Returns how many."""
    starts = period_starts()
    raised = 0
    with connection().cursor() as cur:
        cur.execute(_DUE, (starts["day"], starts["week"], starts["month"]))
        for row in cur.fetchall():
            raised += _warn(cur, row)
    return raised


def _warn(cur: Any, row: Any) -> int:
    cur.execute(
        "INSERT INTO budget_alerts (seat_id, metric, period, period_start) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING seat_id",
        (row["seat_id"], row["metric"], row["period"], row["period_start"]),
    )
    if cur.fetchone() is None or row["reports_to"] is None:
        return 0
    share = round(100 * float(row["amount"]) / float(row["cap"]))
    open_item(
        cur,
        NewItem(kind="budget", addressed_to=uuid.UUID(str(row["reports_to"])),
                title=f"{row['title']} has used {share}% of its "
                      f"{ADJECTIVE[row['period']]} {row['metric']} budget",
                tenant_id=None if row["tenant_id"] is None else str(row["tenant_id"]),
                deadline_hours=int(row["item_deadline_hours"]),
                raised_by_seat=uuid.UUID(str(row["seat_id"]))),
        None,
        f"{float(row['amount']):g} of {float(row['cap']):g} spent this {row['period']}. "
        "At the cap it starts no new work until the budget is raised.",
    )
    return 1
