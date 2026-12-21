"""What people corrected in an agent seat's proposals, and taking a lesson back.

DERIVED FROM CRADLE-DECISIONS.md #96. Every correction a person made before
approving an agent's proposal is kept (``services/inbox/_corrections.py``); the
seat's manager reads them here, newest first — where the agent is weak shows as
the same field corrected again and again — and withdraws a lesson that was wrong.
A withdrawn correction stays in the record; it is only no longer taught. A
correction from a fill (#102) names its fill and form instead of an item and a
capability, and lists the changed fields kept but not taught (``untaught``).
"""

from __future__ import annotations

import uuid
from typing import Any

from agent import paging
from agent.authz import Principal, requires
from agent.paging import Page, PageRequest
from agent.services.agent_seats._manage import managed_agent_seat
from agent.services.authz_admin._shared import parse_id, require_human
from agent.services.errors import Conflict, NotFound
from agent.transactions import connection, transactional

_NEWEST = (("-extract(epoch FROM c.created_at)", "numeric"), ("c.id", "uuid"))


@requires("org_agent:list_corrections", risk="read", entity="seat_id")
@transactional
def list_corrections(principal: Principal, seat_id: str,
                     page: PageRequest | None = None) -> Page:
    """What people changed in an agent seat's proposals before approving them,
    newest first: which fields, from what to what, who and why, and whether the
    agent is taught it."""
    require_human(principal)
    page = page or PageRequest()
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "read this agent seat's corrections")
        rest, rest_params = paging.tail(_NEWEST, page)
        cur.execute(
            "SELECT c.id, c.item_id, c.fill_id, c.form_id, c.capability, c.case_ref, "  # nosec B608 - fixed text, values bound
            "  c.before, c.after, c.changed, c.untaught, c.note, u.email AS corrected_by, "
            "  c.created_at, c.teach, c.taught_at, c.withdrawn_at" + paging.sort_keys(_NEWEST)
            + " FROM seat_corrections c LEFT JOIN users u ON u.id = c.corrected_by "
            "WHERE c.seat_id = %s" + rest,
            (row["id"], *rest_params),
        )
        return paging.page_of(cur.fetchall(), page, paging.row_key, _correction)


@requires("org_agent:withdraw_correction", risk="write", entity="seat_id",
          audit_fields=("id",))
@transactional
def withdraw_correction(principal: Principal, seat_id: str, correction_id: str,
                        ) -> dict[str, Any]:
    """Stop teaching an agent seat you manage something a person once corrected —
    a lesson that was wrong, or no longer holds. The correction stays on record."""
    require_human(principal)
    cid = parse_id("correction", correction_id)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "withdraw this agent seat's lessons")
        cur.execute("UPDATE seat_corrections SET withdrawn_at = now(), withdrawn_by = %s "
                    "WHERE id = %s AND seat_id = %s AND withdrawn_at IS NULL RETURNING id",
                    (uuid.UUID(principal.id), cid, row["id"]))
        if cur.fetchone() is None:
            cur.execute("SELECT 1 FROM seat_corrections WHERE id = %s AND seat_id = %s",
                        (cid, row["id"]))
            if cur.fetchone() is None:
                raise NotFound("correction", correction_id)
            raise Conflict("this correction is already withdrawn")
    return {"id": correction_id, "withdrawn": True}


def _text(value: Any) -> str | None:
    return None if value is None else str(value)


def _iso(value: Any) -> str | None:
    return None if value is None else value.isoformat()


def _correction(row: Any) -> dict[str, Any]:
    return {"id": str(row["id"]), "item_id": _text(row["item_id"]),
            "fill_id": _text(row["fill_id"]), "form_id": row["form_id"],
            "capability": row["capability"], "case_ref": row["case_ref"],
            "before": row["before"], "after": row["after"], "changed": list(row["changed"]),
            "untaught": list(row["untaught"]),
            "note": row["note"], "corrected_by": row["corrected_by"],
            "created_at": _iso(row["created_at"]), "teach": row["teach"],
            "taught_at": _iso(row["taught_at"]), "withdrawn_at": _iso(row["withdrawn_at"])}
