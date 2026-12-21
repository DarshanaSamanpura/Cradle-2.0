"""Budgets for agent seats, and what they have spent.

DERIVED FROM docs/reference/INBOX.md §8 and CRADLE-DECISIONS.md #25.

A budget caps one ledger metric — ``calls`` and ``tokens`` (built in), messages sent, a payment total —
for a day, week or month. Whoever manages the agent seat sets it; the gate stops
the agent at the cap and a job warns the owner at the threshold. Spend is the
seat ledger, rolled up over the agent seats a person manages so a manager sees
what their agents cost. At a ``tokens`` cap a seat stops or is only measured: the
application's ``COMPUTE_AT_CAP``, or the seat's own choice (CRADLE-DECISIONS.md #90).
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from agent.authz import Principal, compute, requires
from agent.authz.conditions import PERIODS
from agent.authz.ledger import period_starts
from agent.services.agent_seats._manage import implicit_seat, managed_agent_seat
from agent.services.authz_admin._shared import require_human
from agent.services.errors import Invalid
from agent.transactions import connection, transactional

_METRIC = re.compile(r"^[a-z][a-z0-9_]*$")


def _validated(metric: str, period: str, cap: float | None, warn_at: float) -> None:
    if not _METRIC.match(metric):
        raise Invalid(f"metric {metric!r} must be lowercase snake_case")
    if period not in PERIODS:
        raise Invalid(f"a budget's period is one of {', '.join(PERIODS)}")
    if cap is not None and cap <= 0:
        raise Invalid("a budget's cap must be more than zero — clear it to remove it")
    if not 0 < warn_at <= 1:
        raise Invalid("the warning threshold is a share of the cap, above 0 and at most 1")


@requires("org_agent:set_budget", risk="write", entity="seat_id",
          audit_fields=("metric", "period", "cap"))
@transactional
def set_budget(principal: Principal, seat_id: str, metric: str, period: str,
               cap: float | None, warn_at: float = 0.8) -> dict[str, Any]:
    """Cap what an agent seat you manage may spend of ``metric`` per ``period`` —
    or, with no cap, remove the budget. You are told at ``warn_at`` of the cap;
    at the cap it starts no new work."""
    require_human(principal)
    _validated(metric, period, cap, warn_at)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "set this agent seat's budget")
        if cap is None:
            cur.execute("DELETE FROM seat_budgets WHERE seat_id = %s AND metric = %s "
                        "AND period = %s", (row["id"], metric, period))
        else:
            cur.execute(
                "INSERT INTO seat_budgets (seat_id, metric, period, cap, warn_at, set_by) "
                "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (seat_id, metric, period) "
                "DO UPDATE SET cap = EXCLUDED.cap, warn_at = EXCLUDED.warn_at, "
                "set_by = EXCLUDED.set_by, set_at = now()",
                (row["id"], metric, period, cap, warn_at, uuid.UUID(principal.id)),
            )
    return {"seat_id": seat_id, "metric": metric, "period": period, "cap": cap,
            "warn_at": warn_at}


@requires("org_agent:set_compute_policy", risk="write", entity="seat_id",
          audit_fields=("compute_at_cap",))
@transactional
def set_compute_at_cap(principal: Principal, seat_id: str,
                       at_cap: str | None) -> dict[str, Any]:
    """Choose what an agent seat you manage does at its compute (tokens) budget's
    cap: ``stop`` — no new work until the period turns or the cap is raised — or
    ``measure``, counted only. None follows the application's own setting."""
    require_human(principal)
    if at_cap is not None and at_cap not in compute.CHOICES:
        raise Invalid(f"at the cap a seat does one of {', '.join(compute.CHOICES)}, or none "
                      "to follow the application")
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "set this agent seat's compute policy")
        cur.execute("UPDATE positions SET compute_at_cap = %s WHERE id = %s",
                    (at_cap, row["id"]))
    return {"seat_id": seat_id, "compute_at_cap": at_cap,
            "effective": at_cap or compute.default()}


@requires("org_agent:read_spend", risk="read")
@transactional
def read_spend(principal: Principal, period: str = "month") -> dict[str, Any]:
    """What the agent seats you manage have spent this ``period``, per seat and
    metric, against their budgets — and the totals across them."""
    require_human(principal)
    if period not in PERIODS:
        raise Invalid(f"a period is one of {', '.join(PERIODS)}")
    with connection().cursor() as cur:
        top = (uuid.UUID(principal.seat_id) if principal.seat_id is not None
               else implicit_seat(cur, principal, create=False))
        if top is None:
            return {"period": period, "seats": [], "totals": {}}
        cur.execute(
            "WITH RECURSIVE below(id) AS (SELECT id FROM positions WHERE reports_to = %s "
            "  UNION SELECT p.id FROM positions p JOIN below ON p.reports_to = below.id) "
            "SELECT p.id, p.title, l.metric, l.amount, b.cap FROM positions p "
            "JOIN seat_ledger l ON l.seat_id = p.id AND l.period = %s AND l.period_start = %s "
            "LEFT JOIN seat_budgets b ON b.seat_id = p.id AND b.metric = l.metric "
            "  AND b.period = l.period "
            "WHERE p.seat_type = 'agent' AND p.id IN (SELECT id FROM below) "
            "ORDER BY p.title, l.metric",
            (top, period, period_starts()[period]),
        )
        rows = cur.fetchall()
    seats: dict[str, dict[str, Any]] = {}
    totals: dict[str, float] = {}
    for r in rows:
        seat = seats.setdefault(str(r["id"]), {"id": str(r["id"]), "title": r["title"],
                                               "spent": {}})
        seat["spent"][r["metric"]] = {"amount": float(r["amount"]),
                                      "cap": None if r["cap"] is None else float(r["cap"])}
        totals[r["metric"]] = totals.get(r["metric"], 0.0) + float(r["amount"])
    return {"period": period, "seats": list(seats.values()), "totals": totals}


def _budget_rows(cur: Any, seat: uuid.UUID) -> list[dict[str, Any]]:
    """A seat's budgets with this period's spend — for the agent seat page."""
    cur.execute("SELECT metric, period, cap, warn_at FROM seat_budgets WHERE seat_id = %s "
                "ORDER BY metric, period", (seat,))
    budgets = cur.fetchall()
    starts = period_starts()
    out = []
    for b in budgets:
        cur.execute("SELECT amount FROM seat_ledger WHERE seat_id = %s AND metric = %s "
                    "AND period = %s AND period_start = %s",
                    (seat, b["metric"], b["period"], starts[b["period"]]))
        spent = cur.fetchone()
        out.append({"metric": b["metric"], "period": b["period"], "cap": float(b["cap"]),
                    "warn_at": float(b["warn_at"]),
                    "spent": 0.0 if spent is None else float(spent["amount"])})
    return out
