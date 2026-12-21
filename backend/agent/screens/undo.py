"""Undoing a fill — the person who asked takes back what the Screen Assistant filled.

DERIVED FROM CRADLE-DECISIONS.md #100, #104. The screen restores the form itself; this
marks the fill undone, so it is never compared with what is saved and teaches nothing.
Undo comes with asking: anyone holding ``org_screen_assistant:ask`` may undo their own
fill — no capability of its own to grant or forget — and nobody else's (#104).
"""

from __future__ import annotations

from typing import Any

from agent.authz import Principal
from agent.services.authz_admin._shared import parse_id, require_human, tenant_of
from agent.services.errors import Conflict, NotFound, Refused
from agent.services.screen import ASK, NO_ACCESS
from agent.transactions import connection, transactional


@transactional
def undo_fill(principal: Principal, fill_id: str) -> dict[str, Any]:
    """Undo what the Screen Assistant filled into your form, before you save it. Only
    the person who asked for the fill may undo it; undoing twice changes nothing."""
    require_human(principal)
    if principal.permissions is None or not principal.permissions.allows(ASK):
        raise Refused(NO_ACCESS)
    fill = parse_id("fill", fill_id)
    with connection().cursor() as cur:
        cur.execute(
            "SELECT id, submitted_at, COALESCE(undone_at, now()) AS undone_at, "
            "undone_at IS NULL AS open FROM screen_fills WHERE id = %s "
            "AND requested_by::text = %s AND tenant_id IS NOT DISTINCT FROM %s FOR UPDATE",
            (fill, principal.id, tenant_of(principal)))
        row = cur.fetchone()
        if row is None:
            raise NotFound("fill", fill_id)  # someone else's fill is not shown to exist
        if row["submitted_at"] is not None:
            raise Conflict("this fill was saved with the form; change the form instead",
                           code="fill_submitted")
        if row["open"]:
            cur.execute("UPDATE screen_fills SET undone_at = %s WHERE id = %s",
                        (row["undone_at"], fill))
    return {"fill_id": fill_id, "undone_at": row["undone_at"].isoformat()}
