"""What people corrected, taught back to the agent seat that proposed it.

DERIVED FROM CRADLE-DECISIONS.md #97 (stage C, item 7; the developer chose on
2026-10-19: into the seat's memory and into its briefing). A correction kept at
approval (#96) and marked to teach reaches the seat two ways:

* **its briefing** — ``## What people corrected`` on every turn: the
  ``MAX_LESSONS`` newest lessons for capabilities the seat holds now, read from
  the database on the turn, so a withdrawn lesson is gone from the next turn.
  Memory recall is fuzzy; this makes a recent lesson certain to be seen.
* **its HippoDb fabric** — one concept per lesson, written by the
  ``teach_corrections`` job after the approval committed, never inside it, and
  retried on the next tick while HippoDb is unreachable. HippoDb deletes nothing,
  so a withdrawn lesson the fabric already holds gets a fact saying so.

A correction from a fill (#102) — what a person changed in what the Screen
Assistant filled before saving the form — is taught the same two ways, phrased
"When you fill <form>: …", and only its taught fields: a form's ``never_teach``
fields are kept on record, never in a lesson. Its briefing is the form's
(``describe_form_lessons``), read on every turn on that form.

A system read and a system job for the seat runtime, like ``open_loops.py`` —
not capabilities: nothing here is reachable by a caller.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Callable, Iterable
from typing import Any

from agent.logging_config import log_req, log_res
from agent.transactions import connection, transactional

log = logging.getLogger("hippodb.lessons")

#: How many lessons the briefing lists — the newest. Older ones stay in memory.
MAX_LESSONS = 5
#: How many lessons one job tick writes to HippoDb.
BATCH = 20
NOTHING = "Nothing yet."
_VALUE_CHARS = 200

HippoFactory = Callable[[str], Any]


def _value(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= _VALUE_CHARS else text[:_VALUE_CHARS - 1] + "…"


def _taught(row: Any) -> list[str]:
    """The changed fields a lesson teaches — all but a form's never_teach ones."""
    untaught = set(row.get("untaught") or ())
    return [f for f in row["changed"] if f not in untaught]


def _sentence(row: Any, name: str) -> str:
    """One lesson as the agent reads it."""
    before, after = row["before"], row["after"]
    verb, wrote = (("fill", "filled") if row.get("form_id") else ("use", "wrote"))
    changes = "; ".join(f"{f}: you {wrote} {_value(before.get(f))}, {row['by'] or 'a person'} "
                        f"changed it to {_value(after.get(f))}" for f in _taught(row)
                        if f in before or f in after)
    why = f" — \"{row['note']}\"" if row["note"] else ""
    return f"- When you {verb} {name}: {changes or 'a person changed what you proposed'}{why}"


@transactional
def describe_lessons(seat_id: str, names: dict[str, str]) -> str:
    """The briefing's lessons for ``seat_id``: the newest corrections marked to
    teach and not withdrawn, for the capabilities in ``names`` (capability key ->
    tool name, what the seat is offered now). Read straight from the record, so a
    lesson is in the briefing as soon as it is kept, before memory holds it."""
    if not names:
        return NOTHING
    with connection().cursor() as cur:
        cur.execute(
            "SELECT c.capability, c.before, c.after, c.changed, c.note, u.email AS by "
            "FROM seat_corrections c LEFT JOIN users u ON u.id = c.corrected_by "
            "WHERE c.seat_id = %s AND c.teach AND c.withdrawn_at IS NULL "
            "AND c.capability = ANY(%s) ORDER BY c.created_at DESC LIMIT %s",
            (uuid.UUID(seat_id), sorted(names), MAX_LESSONS))
        rows = cur.fetchall()
    if not rows:
        return NOTHING
    return "\n".join([*(_sentence(r, names[r["capability"]]) for r in rows),
                      "Do what these say next time, unless the case is different."])


@transactional
def describe_form_lessons(seat_id: str, form_id: str, form_title: str) -> str:
    """The Screen Assistant's lessons for one form: the newest corrections people
    made to its fills, marked to teach and not withdrawn (#102)."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT c.form_id, c.before, c.after, c.changed, c.untaught, c.note, "
            "  u.email AS by FROM seat_corrections c "
            "LEFT JOIN users u ON u.id = c.corrected_by "
            "WHERE c.seat_id = %s AND c.form_id = %s AND c.teach AND c.withdrawn_at IS NULL "
            "ORDER BY c.created_at DESC LIMIT %s",
            (uuid.UUID(seat_id), form_id, MAX_LESSONS))
        rows = cur.fetchall()
    if not rows:
        return NOTHING
    return "\n".join([*(_sentence(r, form_title) for r in rows),
                      "Fill it this way next time, unless the case is different."])


# ── Into the seat's memory ──────────────────────────────────────────


def _subject(row: Any) -> str:
    return f"form {row['form_id']}" if row.get("form_id") else str(row["capability"])


def _concept(row: Any) -> dict[str, Any]:
    subject = _subject(row)
    label = f"Correction {str(row['id'])[:8]} to {subject}"
    facts = [{"attribute": f"changed {f}",
              "value": f"from {_value(row['before'].get(f))} to {_value(row['after'].get(f))}"}
             for f in _taught(row)]
    if row["note"]:
        facts.append({"attribute": "why", "value": row["note"]})
    facts.append({"attribute": "corrected by", "value": row["by"] or "a person"})
    description = (f"A person changed what you filled into {subject} before saving it. "
                   "Fill it the corrected way next time." if row.get("form_id") else
                   f"A person corrected a proposal to {subject} before approving it. "
                   "Follow the corrected version next time.")
    return {"label": label, "type": "LESSON", "tags": ["correction", subject],
            "description": description, "facts": facts}


def _withdrawn(row: Any) -> dict[str, Any]:
    return {"label": f"Correction {str(row['id'])[:8]} to {_subject(row)}",
            "tags": ["correction", "withdrawn"],
            "facts": [{"attribute": "withdrawn",
                       "value": "yes — a person took this lesson back: do not follow it"}]}


@transactional
def _pending(limit: int) -> list[Any]:
    with connection().cursor() as cur:
        cur.execute(
            "SELECT c.id, c.capability, c.form_id, c.before, c.after, c.changed, "
            "  c.untaught, c.note, u.email AS by, p.fabric_name, "
            "  c.withdrawn_at IS NOT NULL AS withdrawn "
            "FROM seat_corrections c JOIN positions p ON p.id = c.seat_id "
            "LEFT JOIN users u ON u.id = c.corrected_by "
            "WHERE p.fabric_name IS NOT NULL AND c.teach AND ("
            "  (c.taught_at IS NULL AND c.withdrawn_at IS NULL) OR "
            "  (c.taught_at IS NOT NULL AND c.withdrawn_at IS NOT NULL "
            "   AND c.unlearned_at IS NULL)) "
            "ORDER BY c.created_at LIMIT %s", (limit,))
        return list(cur.fetchall())


@transactional
def _mark(ids: Iterable[uuid.UUID], column: str) -> None:
    with connection().cursor() as cur:
        cur.execute(f"UPDATE seat_corrections SET {column} = now() "  # nosec B608 - column is one of two literals
                    "WHERE id = ANY(%s)", (list(ids),))


async def _write(hippo_for: HippoFactory, rows: list[Any]) -> tuple[list[Any], list[Any]]:
    taught: list[Any] = []
    unlearned: list[Any] = []
    for row in rows:
        hippo = hippo_for(row["fabric_name"])
        concept = _withdrawn(row) if row["withdrawn"] else _concept(row)
        log_req(log, "LESSON_INGEST", row["fabric_name"], label=concept["label"])
        try:
            await hippo.ingest([concept])
            log_res(log, "LESSON_INGEST", row["fabric_name"], withdrawn=row["withdrawn"])
        except Exception:
            log.exception("teaching correction %s to fabric %s failed — retried next tick",
                          row["id"], row["fabric_name"])
            continue
        finally:
            await hippo.close()
        (unlearned if row["withdrawn"] else taught).append(row["id"])
    return taught, unlearned


def teach_corrections(hippo_for: HippoFactory, limit: int = BATCH) -> int:
    """The ``teach_corrections`` job: write the corrections waiting to be taught —
    and the withdrawals of taught ones — into their seats' fabrics. How many it
    wrote; a failure is left for the next tick."""
    rows = _pending(limit)
    if not rows:
        return 0
    taught, unlearned = asyncio.run(_write(hippo_for, rows))
    if taught:
        _mark(taught, "taught_at")
    if unlearned:
        _mark(unlearned, "unlearned_at")
    return len(taught) + len(unlearned)


def hippo_client(base_url: str, api_key: str = "") -> HippoFactory:
    """A factory of HippoDb clients, one per fabric, for the job — with the
    engine's API key (`agent/hippo.py`)."""
    from agent.hippo import open_client

    return lambda fabric: open_client(base_url, fabric, api_key)
