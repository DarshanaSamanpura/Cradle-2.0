"""Vacancies and the inbox — called by the chart services, in their transaction.

DERIVED FROM docs/reference/INBOX.md §7 and VIRTUAL-EMPLOYEES.md §3
("Vacancies", agreed 2026-10-03).

A vacant seat's items are found by whoever covers it when they read their inbox
(``_items.covered_seats``), so nothing here moves them. What this adds:

* **announce** — when a seat with agent seats beneath it falls vacant, one
  ``vacancy`` item for the seat above names the agents now reporting to it, so a
  resignation is a visible event rather than a sudden flood;
* **filled** — appointing someone closes that announcement;
* **retired** — a retired seat can never be filled, so its open items go to the
  seat above it for good.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.services.inbox._items import NewItem, add_message, open_item
from agent.services.inbox._seats import parent_of


def _vacant(cur: Any, seat: uuid.UUID) -> bool:
    cur.execute("SELECT 1 FROM position_holders WHERE position_id = %s AND until IS NULL",
                (seat,))
    return cur.fetchone() is None


def announce_if_vacant(cur: Any, seat: uuid.UUID, tenant_id: str | None) -> uuid.UUID | None:
    """Raise the vacancy item for ``seat`` if it is now vacant and agents report to
    it. Returns the item's id, or None if there was nothing to announce."""
    if not _vacant(cur, seat):
        return None
    cur.execute("SELECT title FROM positions WHERE reports_to = %s AND seat_type = 'agent' "
                "AND retired_at IS NULL ORDER BY title", (seat,))
    agents = [r["title"] for r in cur.fetchall()]
    above = parent_of(cur, seat)
    if not agents or above is None:
        return None
    cur.execute("SELECT title FROM positions WHERE id = %s", (seat,))
    row = cur.fetchone()
    title = "a seat" if row is None else row["title"]
    item_id, _ = open_item(
        cur,
        NewItem(kind="vacancy", addressed_to=above, title=f"{title} is vacant",
                tenant_id=tenant_id, deadline_hours=48, dedupe_key=f"vacancy:{seat}"),
        None,
        f"{title} is vacant. Until it is filled, these agent seats report to you, and "
        f"their items come to you: {', '.join(agents)}.",
    )
    return item_id


def close_if_filled(cur: Any, seat: uuid.UUID, by: str) -> None:
    """Close the open vacancy item for ``seat`` — it has a holder again."""
    cur.execute("UPDATE inbox_items SET state = 'cancelled', resolved_at = now(), "
                "resolved_by = %s, resolution_note = 'filled' "
                "WHERE dedupe_key = %s AND state = 'open' RETURNING id",
                (uuid.UUID(by), f"vacancy:{seat}"))
    for row in cur.fetchall():
        add_message(cur, row["id"], "system", None, "Filled — the seat has a holder again")


def hand_up_items(cur: Any, seat: uuid.UUID) -> None:
    """Move a retired seat's open items to the seat above, recorded on each."""
    above = parent_of(cur, seat)
    if above is None:
        return
    cur.execute("UPDATE inbox_items SET addressed_to = %s WHERE addressed_to = %s "
                "AND state = 'open' RETURNING id", (above, seat))
    for row in cur.fetchall():
        add_message(cur, row["id"], "system", None,
                    "Its seat was retired — moved to the seat above")
