"""A person saved a form the Screen Assistant filled — what they changed becomes a lesson.

DERIVED FROM CRADLE-DECISIONS.md #102 (screen awareness D5, decided with the developer
on 2026-10-19). "Before" is Core's own fill record, never the browser's word. The
project's save service adds one call, inside its own ``@transactional`` save and as
the person saving::

    record_submit(principal, fill_id, {"labour_hours": 2, "price": 180})

Only the person who asked for the fill reports it, and once: anyone else's fill is
not found, a second report is a conflict — both roll the save back, so call it once.
An undone fill teaches nothing and records nothing. Each filled field is compared with
the value submitted for it; a field the form did not send is left out, and one the
assistant never filled is the person's own. Every changed field is kept; the form's
``never_teach`` ones are kept but never taught. The lessons reach the Screen
Assistant's briefing for that form at once and its memory through
``teach_corrections`` (``agent/seats/lessons.py``), withdrawable as any other.
"""

from __future__ import annotations

import math
import uuid
from typing import Any

from psycopg.types.json import Jsonb

from agent.authz import Principal
from agent.screens import forms
from agent.services.authz_admin._shared import parse_id, require_human
from agent.services.errors import Conflict, NotFound
from agent.transactions import connection, transactional


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def same(filled: Any, submitted: Any) -> bool:
    """Whether the person kept what was filled: equal, equal as numbers ("1.50" and
    1.5), or equal as trimmed text — a form sends text."""
    if filled == submitted:
        return True
    a, b = _number(filled), _number(submitted)
    if a is not None and b is not None:
        return a == b
    return str("" if filled is None else filled).strip() == str(
        "" if submitted is None else submitted).strip()


def changed_fields(filled: dict[str, Any], submitted: dict[str, Any]) -> list[str]:
    """The filled fields the person changed before saving, in name order."""
    return sorted(name for name, entry in filled.items()
                  if name in submitted and not same(entry.get("value"), submitted[name]))


@transactional
def record_submit(principal: Principal, fill_id: str, submitted: dict[str, Any],
                  ) -> dict[str, Any]:
    """Report that the person's save used fill ``fill_id`` with these field values;
    what they changed is kept as a correction. Call it inside the save's transaction."""
    require_human(principal)
    fid = parse_id("fill", fill_id)
    with connection().cursor() as cur:
        cur.execute(
            "SELECT id, seat_id, tenant_id, form_id, fields, undone_at, submitted_at "
            "FROM screen_fills WHERE id = %s AND requested_by::text = %s FOR UPDATE",
            (fid, principal.id))
        fill = cur.fetchone()
        if fill is None:
            raise NotFound("fill", fill_id)
        if fill["submitted_at"] is not None:
            raise Conflict("this fill's save is already reported", code="fill_submitted")
        if fill["undone_at"] is not None:
            return {"fill_id": fill_id, "changed": [], "note": "the fill was undone"}
        cur.execute("UPDATE screen_fills SET submitted_at = now() WHERE id = %s", (fid,))
        changed = changed_fields(dict(fill["fields"]), submitted)
        if changed:
            _keep(cur, principal, fill, changed, submitted)
    return {"fill_id": fill_id, "changed": changed}


def _keep(cur: Any, principal: Principal, fill: Any, changed: list[str],
          submitted: dict[str, Any]) -> None:
    form = forms.get(fill["form_id"])
    never = set(form.never_teach) if form is not None else set(changed)
    untaught = [name for name in changed if name in never]
    before = {name: entry.get("value") for name, entry in dict(fill["fields"]).items()}
    after = {name: submitted[name] for name in before if name in submitted}
    cur.execute(
        "INSERT INTO seat_corrections (seat_id, tenant_id, fill_id, form_id, before, after, "
        "changed, untaught, corrected_by, teach) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (fill["seat_id"], None if fill["tenant_id"] is None else str(fill["tenant_id"]),
         fill["id"], fill["form_id"], Jsonb(before), Jsonb(after), changed, untaught,
         uuid.UUID(principal.id), len(untaught) < len(changed)))
