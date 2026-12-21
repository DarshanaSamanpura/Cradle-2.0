"""Stuck items — a case waiting too long in a seat's pile. Called by the sweep.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §8.

One item per stuck episode: the dedupe key includes when the case entered the
pile, and an item that was already raised for that episode — open or decided —
is never raised again. A case that leaves the pile and comes back later is a
new episode, and complains again.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from agent import business_time
from agent.services.inbox._items import NewItem, open_item
from agent.transactions import connection, transactional


@transactional
def raise_stuck(seat_id: str, parent: uuid.UUID, seat_title: str, case_ref: str,
                since: datetime, hours: int, tenant_id: str | None) -> bool:
    """Raise the stuck item for this episode, unless it was raised before."""
    key = f"stuck:{seat_id}:{case_ref}:{since.astimezone(UTC).isoformat()}"
    with connection().cursor() as cur:
        cur.execute("SELECT 1 FROM inbox_items WHERE dedupe_key = %s", (key,))
        if cur.fetchone() is not None:
            return False
        open_item(
            cur,
            NewItem(kind="stuck", addressed_to=parent,
                    title=f"{case_ref} has waited over {hours} hours for {seat_title}",
                    tenant_id=tenant_id, deadline_hours=48, raised_by_seat=uuid.UUID(seat_id),
                    case_ref=case_ref, dedupe_key=key),
            None,
            f"{case_ref} has been waiting for {seat_title} since {business_time.describe(since)}.",
        )
    return True
