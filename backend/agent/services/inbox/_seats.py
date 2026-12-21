"""Where an agent seat's items go. Private to the inbox services."""

from __future__ import annotations

import uuid
from typing import Any

from agent.services.errors import NotFound


def parent_of_agent_seat(cur: Any, seat: str) -> tuple[uuid.UUID, int]:
    """The seat above an agent seat — where its items are addressed — and the
    agent seat's item deadline in hours."""
    cur.execute("SELECT reports_to, item_deadline_hours FROM positions "
                "WHERE id = %s AND seat_type = 'agent'", (uuid.UUID(seat),))
    row = cur.fetchone()
    if row is None or row["reports_to"] is None:
        raise NotFound("agent seat", seat)
    return uuid.UUID(str(row["reports_to"])), int(row["item_deadline_hours"])


def parent_of(cur: Any, seat: uuid.UUID) -> uuid.UUID | None:
    """The seat above ``seat``, or None at the top of the chart."""
    cur.execute("SELECT reports_to FROM positions WHERE id = %s", (seat,))
    row = cur.fetchone()
    return None if row is None or row["reports_to"] is None else uuid.UUID(str(row["reports_to"]))
