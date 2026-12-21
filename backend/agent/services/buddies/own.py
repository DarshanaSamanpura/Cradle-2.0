"""A person's own buddy — seeing it, and narrowing it (My access).

DERIVED FROM CRADLE-DECISIONS.md #114 (B3). Only ever the caller's own: there is no
parameter naming whose buddy, so no one reads or narrows another's here.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.services.authz_admin._shared import require_human
from agent.services.buddies._targets import live_capability, set_withheld
from agent.services.errors import Conflict
from agent.transactions import connection, transactional

CHAT = "buddy:chat"
NO_ACCESS = "You don't have access to your assistant yet — ask your administrator."
NO_BUDDY = ("You don't have an assistant yet — ask your administrator. People on the chart "
            "get one automatically; others when an administrator switches it on for them.")


@requires("buddy:read", risk="read")
@transactional
def get_my_buddy(principal: Principal) -> dict[str, Any]:
    """Your own buddy: whether you have one, whether it is paused and why, its calls a
    day, and what it does not use — withheld by you, or by an administrator for a
    group of yours."""
    require_human(principal)
    me = uuid.UUID(principal.id)
    with connection().cursor() as cur:
        cur.execute("SELECT b.id, b.title, b.stopped_at, b.stop_reason, b.stopped_by_switch, "
                    "  (SELECT cap FROM seat_budgets s WHERE s.seat_id = b.id "
                    "   AND s.metric = 'calls' AND s.period = 'day') AS calls_per_day "
                    "FROM positions b WHERE b.buddy_for = %s AND b.retired_at IS NULL", (me,))
        row = cur.fetchone()
        if row is None:
            return {"buddy": None, "message": NO_BUDDY, "withheld": []}
        return {"buddy": _shown(row), "message": None, "withheld": _withheld(cur, me)}


def _shown(row: Any) -> dict[str, Any]:
    return {"id": str(row["id"]), "title": row["title"],
            "paused": row["stopped_at"] is not None,
            "paused_reason": row["stop_reason"],
            "switched_off_by_administrator": bool(row["stopped_by_switch"]),
            "calls_per_day": None if row["calls_per_day"] is None
            else int(row["calls_per_day"])}


def _withheld(cur: Any, me: uuid.UUID) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT w.capability, w.scope, g.name AS group_name FROM buddy_withheld w "
        "LEFT JOIN groups g ON w.scope = 'group' AND g.id = w.target_id "
        "WHERE (w.scope = 'person' AND w.target_id = %(me)s) "
        "   OR (w.scope = 'group' AND w.target_id IN (SELECT pg.group_id "
        "     FROM principal_groups pg WHERE pg.principal_id = %(me)s "
        "     OR pg.principal_id IN (SELECT h.position_id FROM position_holders h "
        "       JOIN positions p ON p.id = h.position_id WHERE h.holder_id = %(me)s "
        "       AND h.until IS NULL AND p.retired_at IS NULL))) "
        "ORDER BY w.capability, w.scope, g.name", {"me": me})
    return [{"capability": r["capability"],
             "by": "you" if r["scope"] == "person" else "administrator",
             "group": r["group_name"]} for r in cur.fetchall()]


@requires("buddy:chat", risk="read")
@transactional
def chat_with_my_buddy(principal: Principal) -> dict[str, Any]:
    """Talk to your own buddy. It works with what you may do in the seat you act in
    now, less what is withheld, and asks you before anything irreversible or outside
    the system. Talking adds nothing to what it may do."""
    require_human(principal)
    with connection().cursor() as cur:
        cur.execute(
            "SELECT b.id, b.title, b.description, b.fabric_name, "
            "  (SELECT h.holder_id FROM position_holders h WHERE h.position_id = b.id "
            "   AND h.until IS NULL LIMIT 1) AS agent_id "
            "FROM positions b WHERE b.buddy_for = %s AND b.retired_at IS NULL",
            (uuid.UUID(principal.id),))
        row = cur.fetchone()
    if row is None or row["agent_id"] is None:
        raise Conflict(NO_BUDDY, code="no_buddy")
    return {"seat_id": str(row["id"]), "title": row["title"],
            "agent_id": str(row["agent_id"]), "fabric_name": row["fabric_name"],
            "job": row["description"] or ""}


@requires("buddy:withhold", risk="write", audit_fields=("capability", "withheld"))
@transactional
def withhold_from_my_buddy(principal: Principal, capability: str,
                           withheld: bool) -> dict[str, Any]:
    """Stop your own buddy using ``capability`` — you still may, it just will not do it
    for you. ``withheld=False`` gives it back; what an administrator withheld for a
    group of yours stays withheld."""
    require_human(principal)
    with connection().cursor() as cur:
        key = live_capability(cur, capability)
        set_withheld(cur, principal, ("person", uuid.UUID(principal.id), key), withheld)
    return {"capability": capability, "withheld": withheld}
