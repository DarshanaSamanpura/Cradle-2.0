"""Reading an agent seat's schedules."""

from __future__ import annotations

from agent import paging
from agent.authz import Principal, requires
from agent.paging import Page, PageRequest
from agent.services.org_schedules._shared import COLUMNS, shaped, target_seat
from agent.transactions import connection, transactional


@requires("org_schedule:list", risk="read")
@transactional
def list_schedules(principal: Principal, seat_id: str,
                   page: PageRequest | None = None) -> Page:
    """An agent seat's live schedules, a page at a time, soonest first, each with
    its next runs in its time zone."""
    page = page or PageRequest()
    rest, rest_params = paging.tail(_SOONEST, page)
    with connection().cursor() as cur:
        seat = target_seat(cur, principal, seat_id, "see that agent seat's schedules")
        cur.execute(f"SELECT {COLUMNS}{paging.sort_keys(_SOONEST)} FROM schedules "  # nosec B608 — fixed columns
                    "WHERE seat_id = %s AND deleted_at IS NULL" + rest, (seat, *rest_params))
        return paging.page_of(cur.fetchall(), page, paging.row_key, shaped)


# Soonest first; schedules with no next run (finished one-offs) last.
_SOONEST = (("next_run_at IS NULL", "boolean"),
            ("COALESCE(next_run_at, 'epoch'::timestamptz)", "timestamptz"),
            ("created_at", "timestamptz"), ("id", "uuid"))
