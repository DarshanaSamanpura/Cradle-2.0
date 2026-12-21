"""Work claims — at most one run per seat and case at a time.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §6 and CRADLE-DECISIONS.md #32.

Claiming is one statement: insert the claim, or take over one whose lease has
run out — and only one claimant wins. A duplicate event, a second replica, a
sweep racing a delivery: all find the claim taken and stop. Leases expire, so a
case held by a pod that died is free again rather than stuck. Each call is its
own short transaction, so a claim is visible to every other pod the moment it is
taken, and nothing is held while the agent runs.

A claim also says whether the case is **waiting** on someone else once the run is
over (CRADLE-DECISIONS.md #69). ``release`` sets ``waiting_on = 'person'`` when the
run left an open inbox item its seat raised; ``wait_outside`` (the agent's
``wait_for_outside_reply`` tool) sets ``'outside'`` with a time limit. Nothing but
Cradle sets the first: the model is never trusted to say it is waiting on a person.
A new claim clears both — a fresh event means the run starts over.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from agent.transactions import connection, transactional


@transactional
def claim(seat: str, case_ref: str, token: str, lease_minutes: int) -> bool:
    """Take the claim on ``case_ref`` for ``seat``. True if this caller now holds it."""
    with connection().cursor() as cur:
        cur.execute(
            "INSERT INTO work_claims (seat_id, case_ref, claimed_by, expires_at) "
            "VALUES (%s, %s, %s, now() + make_interval(mins => %s)) "
            "ON CONFLICT (seat_id, case_ref) DO UPDATE SET claimed_by = EXCLUDED.claimed_by, "
            "claimed_at = now(), expires_at = EXCLUDED.expires_at, waiting_on = NULL, "
            "waiting_item = NULL, waiting_until = NULL, waiting_reason = NULL "
            "WHERE work_claims.expires_at <= now() RETURNING claimed_by",
            (uuid.UUID(seat), case_ref, token, lease_minutes),
        )
        return cur.fetchone() is not None


@transactional
def renew(seat: str, case_ref: str, token: str, lease_minutes: int) -> bool:
    """Extend a claim this caller still holds — for a long run. False if it lost it."""
    with connection().cursor() as cur:
        cur.execute("UPDATE work_claims SET expires_at = now() + make_interval(mins => %s) "
                    "WHERE seat_id = %s AND case_ref = %s AND claimed_by = %s RETURNING 1",
                    (lease_minutes, uuid.UUID(seat), case_ref, token))
        return cur.fetchone() is not None


#: An item the seat raised during this run, or on this case, still open: the case
#: now waits on a person. The latest one is the one recorded. A gap report never
#: parks a case: the agent reports it and carries on (CRADLE-DECISIONS.md #88).
_LEFT_OPEN = (
    "SELECT i.id FROM inbox_items i, work_claims c "
    "WHERE c.seat_id = %s AND c.case_ref = %s AND i.raised_by_seat = c.seat_id "
    "AND i.state = 'open' AND i.kind <> 'gap' "
    "AND (i.created_at >= c.claimed_at OR i.case_ref = c.case_ref) "
    "ORDER BY i.created_at DESC LIMIT 1"
)


#: A run's effect on the sweep's back-off (#91): None leaves the count alone,
#: True adds a quiet run, False starts it over.
_QUIET = ("quiet_runs = CASE WHEN %(quiet)s::boolean IS NULL THEN quiet_runs "
          "WHEN %(quiet)s::boolean THEN quiet_runs + 1 ELSE 0 END")


@transactional
def release(seat: str, case_ref: str, token: str, quiet: bool | None = None) -> None:
    """Give the claim up — only if this caller still holds it — and stamp when the
    run finished, so a sweep can leave a case it has just looked at alone. If the
    run left an open item for a person, the case waits on it (#69); otherwise an
    outside wait the agent set during this run stands, and nothing else does.
    ``quiet`` counts the run toward the sweep's back-off, or starts it over (#91)."""
    sid = uuid.UUID(seat)
    keys = {"seat": sid, "case": case_ref, "token": token, "quiet": quiet}
    with connection().cursor() as cur:
        cur.execute(_LEFT_OPEN, (sid, case_ref))
        row = cur.fetchone()
        if row is not None:
            cur.execute("UPDATE work_claims SET expires_at = now(), finished_at = now(), "  # nosec B608
                        "waiting_on = 'person', waiting_item = %(item)s, waiting_until = NULL, "
                        "waiting_reason = NULL, " + _QUIET + " "
                        "WHERE seat_id = %(seat)s AND case_ref = %(case)s "
                        "AND claimed_by = %(token)s", {**keys, "item": row["id"]})
            return
        cur.execute("UPDATE work_claims SET expires_at = now(), finished_at = now(), "  # nosec B608
                    "waiting_on = CASE WHEN waiting_on = 'outside' THEN waiting_on END, "
                    "waiting_item = NULL, "
                    "waiting_until = CASE WHEN waiting_on = 'outside' THEN waiting_until END, "
                    "waiting_reason = CASE WHEN waiting_on = 'outside' THEN waiting_reason END, "
                    + _QUIET + " "
                    "WHERE seat_id = %(seat)s AND case_ref = %(case)s AND claimed_by = %(token)s",
                    keys)


def wait_outside(cur: Any, seat: str, case_ref: str, hours: int, reason: str,
                 ) -> datetime | None:
    """Mark the case this seat is working on now as waiting on someone outside, for
    ``hours``. Returns when the wait ends — None if the seat holds no live claim."""
    cur.execute(
        "UPDATE work_claims SET waiting_on = 'outside', waiting_item = NULL, "
        "waiting_until = now() + make_interval(hours => %s), waiting_reason = %s "
        "WHERE seat_id = %s AND case_ref = %s AND expires_at > now() RETURNING waiting_until",
        (hours, reason, uuid.UUID(seat), case_ref))
    row = cur.fetchone()
    return None if row is None else row["waiting_until"]


def item_decided(cur: Any, item_id: Any) -> None:
    """The person answered: every case waiting on this item is open again."""
    cur.execute("UPDATE work_claims SET waiting_on = NULL, waiting_item = NULL "
                "WHERE waiting_item = %s", (item_id,))
