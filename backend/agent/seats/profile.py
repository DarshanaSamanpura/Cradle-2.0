"""What an agent seat is, read for the runtime: its title, job and fabric.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §3 ("The seat points at its
memory"). A system read for the seat runtime, like ``claims.py`` — not a
capability: the seat's own agent is already resolved and gated by the time its
handler runs, and nothing here leaves the process.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from agent.transactions import connection, transactional


@dataclass(frozen=True)
class SeatProfile:
    title: str
    job: str
    fabric: str


@transactional
def seat_profile(seat_id: str) -> SeatProfile | None:
    """The live agent seat's profile, or None once it is retired or gone."""
    with connection().cursor() as cur:
        cur.execute("SELECT title, description, fabric_name FROM positions "
                    "WHERE id = %s AND seat_type = 'agent' AND retired_at IS NULL",
                    (uuid.UUID(seat_id),))
        row = cur.fetchone()
    if row is None or not row["fabric_name"]:
        return None
    return SeatProfile(title=row["title"], job=row["description"] or "",
                       fabric=row["fabric_name"])
