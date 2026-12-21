"""What an agent seat is already waiting on, told to it on every turn.

DERIVED FROM docs/reference/AGENT-RUNTIME.md ("What an agent is waiting on") and
CRADLE-DECISIONS.md #87.

Nothing new is recorded: the list is read from what the seat has already left
behind — the open inbox items it raised (questions, approvals it waits for, a
spent budget, a case reported stuck, a gap it reported), the cases it said wait
on someone outside (``wait_for_outside_reply``) and its own live schedules, which
are how an agent promises to come back. Without it an agent woken again on a
case does not know it already asked (the pilot's Parts seat asked five times in
31 minutes). A system read for the seat runtime, like ``profile.py``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from agent import business_time
from agent.transactions import connection, transactional

#: At most this many loops are listed; the rest are counted.
MAX_LOOPS = 25

RULE = ("Do not ask, request, report or schedule again what is listed here: add to "
        "it, or wait for it.")
NOTHING = "Nothing is waiting on anyone."

_ITEMS = (
    "SELECT id, kind, title, case_ref, created_at, times_raised FROM inbox_items "
    "WHERE raised_by_seat = %s AND state = 'open' ORDER BY created_at DESC LIMIT %s"
)
_OUTSIDE = (
    "SELECT case_ref, waiting_reason, waiting_until, finished_at FROM work_claims "
    "WHERE seat_id = %s AND waiting_on = 'outside' AND waiting_until > now() "
    "ORDER BY waiting_until LIMIT %s"
)
_SCHEDULES = (
    "SELECT id, instruction, next_run_at, rrule IS NOT NULL AS repeats FROM schedules "
    "WHERE seat_id = %s AND deleted_at IS NULL AND next_run_at IS NOT NULL "
    "ORDER BY next_run_at LIMIT %s"
)
_SAID = {
    "question": "You asked your owner",
    "beyond_limits": "Beyond your limits, waiting for your owner's approval",
    "confirmation": "Waiting for your owner's approval",
    "budget": "Your budget is spent; your owner was asked about it",
    "stuck": "Your owner was told this has waited too long for you",
    "gap": "You reported something missing",
}


@dataclass(frozen=True)
class OpenLoop:
    """One thing the seat is waiting on. ``since``: when it began; ``due``: when it
    ends or next runs, if it has a time."""

    kind: str
    case_ref: str | None
    title: str
    since: datetime | None = None
    due: datetime | None = None
    item_id: str | None = None
    times_raised: int = 1


@transactional
def open_loops(seat_id: str) -> list[OpenLoop]:
    """The seat's open loops, newest first within each source, at most
    ``MAX_LOOPS`` + 1 so the caller can tell there are more."""
    sid, limit = uuid.UUID(seat_id), MAX_LOOPS + 1
    with connection().cursor() as cur:
        cur.execute(_ITEMS, (sid, limit))
        loops = [OpenLoop(r["kind"], r["case_ref"], r["title"], since=r["created_at"],
                          item_id=str(r["id"]), times_raised=r["times_raised"])
                 for r in cur.fetchall()]
        cur.execute(_OUTSIDE, (sid, limit))
        loops += [OpenLoop("outside", r["case_ref"], r["waiting_reason"] or "",
                           since=r["finished_at"], due=r["waiting_until"])
                  for r in cur.fetchall()]
        cur.execute(_SCHEDULES, (sid, limit))
        loops += [OpenLoop("repeating" if r["repeats"] else "schedule",
                           f"org_schedule:{r['id']}", r["instruction"], due=r["next_run_at"])
                  for r in cur.fetchall()]
    return loops


def describe_open_loops(seat_id: str, case_ref: str | None = None,
                        now: datetime | None = None) -> str:
    """The section the agent reads: the woken case's loops first, then the rest."""
    return render_open_loops(open_loops(seat_id), case_ref, now or datetime.now(UTC))


def render_open_loops(loops: list[OpenLoop], case_ref: str | None, now: datetime) -> str:
    if not loops:
        return NOTHING
    here = [loop for loop in loops if case_ref is not None and loop.case_ref == case_ref]
    rest = [loop for loop in loops if loop not in here]
    lines = [f"- This case ({case_ref}): {_line(loop, now)}" for loop in here]
    lines += [f"- {_case(loop)}{_line(loop, now)}" for loop in rest]
    if len(lines) > MAX_LOOPS:
        lines = [*lines[:MAX_LOOPS], f"- and {len(lines) - MAX_LOOPS} more."]
    return "\n".join([*lines, RULE])


def _case(loop: OpenLoop) -> str:
    return "" if loop.case_ref is None or loop.kind in ("schedule", "repeating") \
        else f"{loop.case_ref}: "


def _line(loop: OpenLoop, now: datetime) -> str:
    title = _short(loop.title)
    if loop.kind == "outside":
        return (f"waiting on someone outside ({title or 'no reason given'}) until "
                f"{_when(loop.due)}; you are not woken for it before then.")
    if loop.kind in ("schedule", "repeating"):
        again = "next runs" if loop.kind == "repeating" else "runs"
        return f"you scheduled \"{title}\"; it {again} {_when(loop.due)}."
    said = _SAID.get(loop.kind, "Open with your owner")
    if loop.kind == "gap":
        counted = "" if loop.times_raised == 1 else f", raised {loop.times_raised} times"
        return (f"{said} {_ago(loop.since, now)}{counted}: \"{title}\" "
                f"(report id {loop.item_id}, for adds_to).")
    return f"{said} {_ago(loop.since, now)}: \"{title}\"."


def _short(text: str, limit: int = 140) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _when(moment: datetime | None) -> str:
    return "some time" if moment is None else business_time.describe(moment)


def _ago(moment: datetime | None, now: datetime) -> str:
    if moment is None:
        return "earlier"
    seconds = max((now - moment) / timedelta(seconds=1), 0)
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {unit}{'' if count == 1 else 's'} ago"
    return "just now"
