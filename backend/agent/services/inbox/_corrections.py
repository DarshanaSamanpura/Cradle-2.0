"""Keeping what a person corrected in an agent's proposal — private to the inbox.

DERIVED FROM CRADLE-DECISIONS.md #96 (stage C, item 7; the developer chose on
2026-10-19 to record every correction and teach it by default). When an approval
runs and succeeds, the version that ran is compared with the agent's first: if
they differ — the person edited it, or the agent revised it in the item's
conversation at their request — one correction is written, in the decision's
transaction, naming the fields that changed, before and after, and the person's
words. Approving the agent's own first version records nothing.

It is taught to the seat (#97) unless the person unticked "teach this" or the
capability declares its corrections one-offs (``@requires(..., learns=False)``):
a quantity cut because a supplier is short this week is not a lesson.
"""

from __future__ import annotations

import uuid
from typing import Any

from psycopg.types.json import Jsonb

from agent.authz import Principal, declarations

#: The changed "field" when the approved proposal calls another capability.
CAPABILITY = "(capability)"


def record(cur: Any, principal: Principal, item: Any, version: int, teach: bool) -> None:
    """The correction an approval of ``version`` makes, if it differs from version 1."""
    if item["raised_by_seat"] is None or version < 2:
        return
    cur.execute("SELECT version, capability, arguments, reasons, proposed_by, created_at "
                "FROM inbox_proposals WHERE item_id = %s AND version IN (1, %s) "
                "ORDER BY version", (item["id"], version))
    first, approved = cur.fetchall()
    changed = _changed(first, approved)
    if not changed:
        return
    spec = declarations().get(approved["capability"])
    cur.execute(
        "INSERT INTO seat_corrections (seat_id, tenant_id, item_id, capability, case_ref, "
        "before, after, changed, note, corrected_by, teach) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (item_id) DO NOTHING",
        (item["raised_by_seat"], item["tenant_id"], item["id"], approved["capability"],
         item["case_ref"], Jsonb(first["arguments"]), Jsonb(approved["arguments"]), changed,
         _note(cur, principal, item, approved), uuid.UUID(principal.id),
         teach and (spec is None or spec.learns)),
    )


def _changed(first: Any, approved: Any) -> list[str]:
    before, after = dict(first["arguments"]), dict(approved["arguments"])
    fields = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if first["capability"] != approved["capability"]:
        fields.insert(0, CAPABILITY)
    return fields


def _note(cur: Any, principal: Principal, item: Any, approved: Any) -> str | None:
    """Why it changed, in the person's words: the note on their own correction, or
    what they last wrote in the item before the agent revised it."""
    if str(approved["proposed_by"]) == principal.id:
        return str(approved["reasons"]) if approved["reasons"] else None
    cur.execute("SELECT body FROM inbox_messages WHERE item_id = %s AND author_kind = 'person' "
                "AND created_at <= %s ORDER BY seq DESC LIMIT 1",
                (item["id"], approved["created_at"]))
    row = cur.fetchone()
    return None if row is None else str(row["body"])


def of_item(cur: Any, item_id: Any) -> dict[str, Any] | None:
    """The correction an item's approval left, as its detail shows it."""
    cur.execute("SELECT id, changed, teach, taught_at, withdrawn_at FROM seat_corrections "
                "WHERE item_id = %s", (item_id,))
    row = cur.fetchone()
    if row is None:
        return None
    return {"id": str(row["id"]), "changed": list(row["changed"]), "teach": row["teach"],
            "taught_at": None if row["taught_at"] is None else row["taught_at"].isoformat(),
            "withdrawn_at": None if row["withdrawn_at"] is None
            else row["withdrawn_at"].isoformat()}
