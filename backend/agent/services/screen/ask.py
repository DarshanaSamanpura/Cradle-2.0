"""Asking the Screen Assistant — who answers a person in the Assistant panel."""

from __future__ import annotations

from typing import Any

from agent.authz import Principal, requires
from agent.screens import forms
from agent.seats import screen_assistant
from agent.services.authz_admin._shared import require_human, tenant_of
from agent.services.errors import Conflict
from agent.transactions import connection, transactional

NOT_SET_UP = ("The Screen Assistant isn't set up for your company — it opens beneath the "
              "System Administrator once one is marked on the chart. Forms work by hand.")
TURNED_OFF = "The Screen Assistant is turned off here. Forms work by hand."
#: What a person without ``org_screen_assistant:ask`` is told, in the panel's words
#: rather than a capability key (CRADLE-DECISIONS.md #105).
NO_ACCESS = ("You don't have access to the Assistant yet. Ask your manager or your System "
             "Administrator to give you access. Forms work by hand.")


def _form_for(principal: Principal, form_id: str | None) -> str | None:
    """The open form, when it is declared and the person may open it — the screen's
    word is never enough (CRADLE-DECISIONS.md #101). Otherwise the turn is help only."""
    form = forms.get(form_id) if form_id else None
    if form is None or principal.permissions is None:
        return None
    return form.id if principal.permissions.allows(form.opens_with) else None


@requires("org_screen_assistant:ask", risk="read")
@transactional
def screen_target(principal: Principal, form_id: str | None = None) -> dict[str, Any]:
    """Talk to your company's Screen Assistant in the Assistant panel: it fills the
    form you have open when you ask and helps you do things here. It only reads;
    you check and submit."""
    require_human(principal)
    if not screen_assistant.enabled():
        raise Conflict(TURNED_OFF, code="screen_assistant_off")
    with connection().cursor() as cur:
        cur.execute(
            "SELECT p.id, p.title, p.fabric_name, p.description, "
            "  (SELECT h.holder_id FROM position_holders h WHERE h.position_id = p.id "
            "   AND h.until IS NULL LIMIT 1) AS agent_id "
            "FROM positions p WHERE p.seat_kind = %s AND p.retired_at IS NULL "
            "AND p.tenant_id IS NOT DISTINCT FROM %s",
            (screen_assistant.KIND, tenant_of(principal)))
        row = cur.fetchone()
    if row is None or row["agent_id"] is None:
        raise Conflict(NOT_SET_UP, code="screen_assistant_not_set_up")
    return {"seat_id": str(row["id"]), "title": row["title"], "agent_id": str(row["agent_id"]),
            "fabric_name": row["fabric_name"], "job": row["description"] or "",
            "form_id": _form_for(principal, form_id)}
