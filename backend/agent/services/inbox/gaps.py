"""Reporting a gap — "this is missing in my world" — once, to the owner.

DERIVED FROM docs/reference/INBOX.md §4 ("Reporting a gap") and
CRADLE-DECISIONS.md #88.

The pilot's Intake seat wrote in 22 of 49 drafts that the labour list it was
told to use did not exist. Its complaint was a requirement, but scattered through
drafts nobody counted. A gap report is the same complaint made once, as an inbox
item for the seat's owner — the person responsible for that agent — counted every
time it is raised again, and moved up the chart on the owner's deadline like any
item. It carries no proposal: it is information, closed by whoever holds it.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.seats import gaps
from agent.seats.context import current_case
from agent.services.errors import Refused
from agent.services.inbox._items import NewItem, add_message, open_item
from agent.services.inbox._seats import parent_of_agent_seat
from agent.transactions import connection, transactional

#: What an agent reads when the gap it reports is already open (CRADLE-DECISIONS.md #88).
ALREADY_REPORTED = ("This gap is already reported and still open; your report was added to "
                    "it and counted. Do not report it again: carry on with what you can do.")


@requires("inbox:report_gap", risk="write", entity_from_result="id", audit_fields=("id",))
@transactional
def report_gap(principal: Principal, what: str, detail: str, topic: str | None = None,
               adds_to: str | None = None, case_ref: str | None = None) -> dict[str, Any]:
    """Report that something your work needs is missing — a list, a rate, a record —
    once, to your owner; reporting it again adds to the open report and counts it."""
    if principal.kind != "agent" or principal.seat_id is None:
        raise Refused("only an agent acting in its seat reports a gap")
    if not what.strip() or not detail.strip():
        raise Refused("a gap report needs what is missing and how it stops your work")
    if topic is not None and topic not in gaps.known_topics():
        raise Refused(f"no gap topic {topic!r}; leave topic out, or use one of: "
                      f"{', '.join(sorted(gaps.known_topics())) or 'none declared'}")
    with connection().cursor() as cur:
        parent, deadline_hours = parent_of_agent_seat(cur, principal.seat_id)
        if adds_to is not None:
            item_id, new = _own_open_gap(cur, principal.seat_id, adds_to), False
        else:
            item_id, new = open_item(cur, NewItem(
                kind="gap", addressed_to=parent, title=f"Missing: {what.strip()}",
                tenant_id=principal.tenant_id, deadline_hours=deadline_hours,
                raised_by_seat=uuid.UUID(principal.seat_id), raised_by=principal.id,
                case_ref=case_ref or current_case(), topic=topic,
                dedupe_key=None if topic is None else f"gap:{parent}:{topic}"),
                None, "Reported by the agent")
        if not new:
            cur.execute("UPDATE inbox_items SET times_raised = times_raised + 1 WHERE id = %s "
                        "RETURNING times_raised", (item_id,))
        add_message(cur, item_id, "agent", principal.id, detail)
        counted = _times_raised(cur, item_id)
    if new:
        return {"id": str(item_id), "times_raised": counted}
    return {"id": str(item_id), "already_open": True, "times_raised": counted,
            "note": ALREADY_REPORTED}


def _own_open_gap(cur: Any, seat: str, item: str) -> uuid.UUID:
    """``adds_to``: an open gap this seat reported — listed in its open loops."""
    try:
        item_id = uuid.UUID(item)
    except ValueError:
        raise Refused(f"{item!r} is not one of your open gap reports") from None
    cur.execute("SELECT id FROM inbox_items WHERE id = %s AND kind = 'gap' AND state = 'open' "
                "AND raised_by_seat = %s", (item_id, uuid.UUID(seat)))
    if cur.fetchone() is None:
        raise Refused(f"{item!r} is not one of your open gap reports")
    return item_id


def _times_raised(cur: Any, item_id: uuid.UUID) -> int:
    cur.execute("SELECT times_raised FROM inbox_items WHERE id = %s", (item_id,))
    row = cur.fetchone()
    return 1 if row is None else int(row["times_raised"])
