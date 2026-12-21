"""The seat ledger — an agent seat's running totals, kept transactionally.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Running totals come from a
ledger, not from events") and CRADLE-DECISIONS.md #21.

A capability declares what it adds — ``@requires(..., ledger={"prepared_total":
"total"})`` adds its ``total`` argument to the ``prepared_total`` metric — and
every call by an agent seat adds to that metric's day, week and month rows in
the same transaction as the action. A rolled-back action leaves the totals
untouched; a committed one is counted, always.

Before a limited call is checked, the rows it will add to are **locked**, so two
concurrent calls by the same seat cannot both pass a weekly limit only one of
them fits: the second waits for the first to commit, then reads its total. That
serializes one seat's calls to one capability, which is the point.

Periods are calendar periods in the business time zone (``BUSINESS_TIMEZONE``,
UTC unless set; ``agent/business_time.py``): the day, the ISO week starting
Monday, the month (CRADLE-DECISIONS.md #71). One zone for the deployment — a
tenant of its own zone is not built. A call's periods are fixed when it is
counted: giving a failed call's amounts back after midnight returns them to the
day they were taken from (``starts``, #73).

One metric needs no declaration: ``calls``. Every capability call an agent seat
makes adds 1 to it, so "200 calls a day" is a budget any seat can have
(CRADLE-DECISIONS.md #65). It is reserved — a capability cannot declare it.
Nor can ``tokens``: every model round of an agent seat's run adds its input and
output tokens to it, after the round (``agent/authz/compute.py``, #90).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

from agent import business_time
from agent.authz.conditions import PERIODS

#: The metric every agent call adds 1 to, whatever the capability declares.
CALLS = "calls"
#: The metric every model round of an agent seat adds its tokens to (#90).
TOKENS = "tokens"
#: Metrics Cradle counts itself; a capability declares neither.
BUILT_IN = frozenset({CALLS, TOKENS})

#: How a period reads in a sentence: "the daily budget".
ADJECTIVE = {"day": "daily", "week": "weekly", "month": "monthly"}


def configure(timezone: str) -> None:
    """Kept for callers of #71; the zone now lives in ``agent.business_time``."""
    business_time.configure(timezone)


def period_starts(now: datetime | None = None) -> dict[str, date]:
    today = (now or datetime.now(UTC)).astimezone(business_time.zone()).date()
    return {"day": today, "week": today - timedelta(days=today.weekday()),
            "month": today.replace(day=1)}


def lock_and_read(cur: Any, seat: str, locking: Iterable[str], metrics: Iterable[str],
                  starts: Mapping[str, date] | None = None) -> dict[str, dict[str, float]]:
    """Lock the current rows of ``locking`` metrics for ``seat`` and read every
    one of ``metrics``. A metric with no row yet reads 0. ``starts``: the periods
    (``period_starts()``), default the current ones."""
    sid, starts = uuid.UUID(seat), starts or period_starts()
    for metric in sorted(set(locking)):  # a fixed order, so two callers cannot deadlock
        for period in PERIODS:
            cur.execute(
                "INSERT INTO seat_ledger (seat_id, metric, period, period_start) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (sid, metric, period, starts[period]),
            )
            cur.execute(
                "SELECT 1 FROM seat_ledger WHERE seat_id = %s AND metric = %s "
                "AND period = %s AND period_start = %s FOR UPDATE",
                (sid, metric, period, starts[period]),
            )
    totals: dict[str, dict[str, float]] = {p: dict.fromkeys(metrics, 0.0) for p in PERIODS}
    cur.execute(
        "SELECT metric, period, amount FROM seat_ledger WHERE seat_id = %s AND ("
        "(period = 'day' AND period_start = %s) OR (period = 'week' AND period_start = %s) "
        "OR (period = 'month' AND period_start = %s))",
        (sid, starts["day"], starts["week"], starts["month"]),
    )
    for row in cur.fetchall():
        totals[row["period"]][row["metric"]] = float(row["amount"])
    return totals


def add(cur: Any, seat: str, amounts: Mapping[str, float],
        starts: Mapping[str, date] | None = None) -> None:
    """Add ``amounts`` to the seat's day, week and month rows — those of
    ``starts``, default the current ones."""
    sid, starts = uuid.UUID(seat), starts or period_starts()
    for metric, amount in sorted(amounts.items()):
        for period in PERIODS:
            cur.execute(
                "INSERT INTO seat_ledger (seat_id, metric, period, period_start, amount) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (seat_id, metric, period, period_start) "
                "DO UPDATE SET amount = seat_ledger.amount + EXCLUDED.amount",
                (sid, metric, period, starts[period], amount),
            )
