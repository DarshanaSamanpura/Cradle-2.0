"""Deadline escalation — the job that moves undecided items up the chart.

DERIVED FROM docs/reference/INBOX.md §6 and CRADLE-DECISIONS.md #23.

Run by the job runner (``agent/jobs.py``), as the system: no principal, and not a
capability — nobody asks for an item to be escalated; time does. Each move is
recorded as a system message in the item's conversation, in the same
transaction.

An item moves to the seat directly above the one it is addressed to, even if
that seat is vacant: whoever covers a vacant seat sees its items (§7), so the
move is never lost. The deadline restarts from the raising seat's own setting.
At the top of the chart the item is marked overdue, once.

``FOR UPDATE SKIP LOCKED`` lets every replica run this at once: each takes the
items no other is holding, and none waits for another.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from agent.services.inbox._items import add_message
from agent.services.inbox._seats import parent_of
from agent.transactions import connection, transactional

_BATCH = 100
_DEFAULT_HOURS = 48


def escalate_overdue(now: datetime | None = None) -> int:
    """Move every open item past its deadline one seat up. Returns how many moved
    or were marked overdue.

    In batches, each its own short transaction, until a batch comes back short:
    a backlog — after downtime, say — is cleared in one tick, and no transaction
    ever holds more than a batch of locks."""
    total = 0
    while True:
        moved = _escalate_batch(now)
        total += moved
        if moved < _BATCH:
            return total


@transactional
def _escalate_batch(now: datetime | None) -> int:
    with connection().cursor() as cur:
        cur.execute(
            "SELECT i.id, i.addressed_to, COALESCE(s.item_deadline_hours, %s) AS hours "
            "FROM inbox_items i LEFT JOIN positions s ON s.id = i.raised_by_seat "
            "WHERE i.state = 'open' AND NOT i.overdue AND i.deadline < COALESCE(%s, now()) "
            "ORDER BY i.deadline LIMIT %s FOR UPDATE OF i SKIP LOCKED",
            (_DEFAULT_HOURS, now, _BATCH),
        )
        due = cur.fetchall()
        for item in due:
            _escalate(cur, item)
    return len(due)


def _escalate(cur: Any, item: Any) -> None:
    above = parent_of(cur, item["addressed_to"])
    if above is None:
        cur.execute("UPDATE inbox_items SET overdue = true WHERE id = %s", (item["id"],))
        add_message(cur, item["id"], "system", None,
                    "Past its deadline at the top of the chart — overdue")
        return
    cur.execute("UPDATE inbox_items SET addressed_to = %s, "
                "deadline = now() + make_interval(hours => %s) WHERE id = %s",
                (above, item["hours"], item["id"]))
    add_message(cur, item["id"], "system", None,
                "Not decided by its deadline — moved to the seat above")
