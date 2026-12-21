"""What an agent seat's runs show: how often it woke, why, and what it used.

DERIVED FROM CRADLE-DECISIONS.md #89 (stage B of Garage Desk's agents review:
ten practice companies saturated HippoDb before anyone could see which agents
were waking). Reads ``seat_runs`` (``agent/seats/runs.py``) for a seat the caller
manages: a summary per day and trigger, and the runs themselves, newest first.
Days are the organization's (``BUSINESS_TIMEZONE``).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from agent import business_time, paging
from agent.authz import Principal, requires
from agent.paging import Page, PageRequest
from agent.services.agent_seats._manage import managed_agent_seat
from agent.services.authz_admin._shared import require_human
from agent.services.errors import Invalid
from agent.transactions import connection, transactional

MAX_DAYS = 90

_SUMMARY = (
    "SELECT (started_at AT TIME ZONE %s)::date AS day, trigger, count(*) AS runs, "
    "count(*) FILTER (WHERE outcome = 'failed') AS failed, "
    "count(*) FILTER (WHERE outcome = 'timed_out') AS timed_out, "
    "count(*) FILTER (WHERE outcome = 'refused') AS refused, "
    "COALESCE(sum(llm_rounds), 0) AS llm_rounds, COALESCE(sum(tokens_in), 0) AS tokens_in, "
    "COALESCE(sum(tokens_out), 0) AS tokens_out, COALESCE(sum(tool_calls), 0) AS tool_calls, "
    "COALESCE(sum(writes), 0) AS writes "
    "FROM seat_runs WHERE seat_id = %s AND started_at >= %s "
    "GROUP BY 1, 2 ORDER BY 1 DESC, 2"
)
_COUNTS = ("runs", "failed", "timed_out", "refused", "llm_rounds", "tokens_in", "tokens_out",
           "tool_calls", "writes")
_BY_PERSON = (
    "SELECT r.requested_by, u.email, count(*) AS runs, "
    "COALESCE(sum(r.tokens_in), 0) AS tokens_in, COALESCE(sum(r.tokens_out), 0) AS tokens_out "
    "FROM seat_runs r LEFT JOIN users u ON u.id = r.requested_by "
    "WHERE r.seat_id = %s AND r.started_at >= %s AND r.requested_by IS NOT NULL "
    "GROUP BY 1, 2 ORDER BY 4 + 5 DESC, 2"
)
#: Newest first, as an ascending key.
_NEWEST = (("-extract(epoch FROM started_at)", "numeric"), ("id", "uuid"))
_RUN_COLUMNS = ("id, trigger, event_key, case_ref, correlation_id, started_at, finished_at, "
                "outcome, refused_why, llm_rounds, tokens_in, tokens_out, tool_calls, writes")


@requires("org_agent:read_activity", risk="read", entity="seat_id")
@transactional
def agent_seat_activity(principal: Principal, seat_id: str, days: int = 7) -> dict[str, Any]:
    """How often an agent seat you manage ran over the last ``days`` days, by day
    and by what woke it — runs, failures, model rounds, tokens, tool calls and
    writes — and, for chat, who asked how much."""
    require_human(principal)
    if not 1 <= days <= MAX_DAYS:
        raise Invalid(f"days must be between 1 and {MAX_DAYS}")
    since = business_time.as_instant(business_time.today() - timedelta(days=days - 1))
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "read this agent seat's activity")
        cur.execute(_SUMMARY, (business_time.zone_name(), row["id"], since))
        rows = cur.fetchall()
        cur.execute(_BY_PERSON, (row["id"], since))
        people = cur.fetchall()
    return {"seat_id": str(row["id"]), "days": days, "since": since.isoformat(),
            "by_day": [{"day": r["day"].isoformat(), "trigger": r["trigger"],
                        **{k: int(r[k]) for k in _COUNTS}} for r in rows],
            "by_person": [{"person": str(p["requested_by"]), "email": p["email"],
                           **{k: int(p[k]) for k in ("runs", "tokens_in", "tokens_out")}}
                          for p in people]}


@requires("org_agent:list_runs", risk="read", entity="seat_id")
@transactional
def list_agent_runs(principal: Principal, seat_id: str,
                    page: PageRequest | None = None) -> Page:
    """The runs of an agent seat you manage, newest first, a page at a time: what
    woke it, on which case, how it ended and what it used."""
    require_human(principal)
    page = page or PageRequest()
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "read this agent seat's runs")
        rest, rest_params = paging.tail(_NEWEST, page)
        cur.execute(
            "SELECT " + _RUN_COLUMNS + paging.sort_keys(_NEWEST)  # nosec B608 - fixed text, values bound
            + " FROM seat_runs WHERE seat_id = %s" + rest,
            (row["id"], *rest_params),
        )
        return paging.page_of(cur.fetchall(), page, paging.row_key, _run)


def _run(row: Any) -> dict[str, Any]:
    return {
        "id": str(row["id"]), "trigger": row["trigger"], "event_key": row["event_key"],
        "case_ref": row["case_ref"], "correlation_id": row["correlation_id"],
        "started_at": row["started_at"].isoformat(),
        "finished_at": None if row["finished_at"] is None else row["finished_at"].isoformat(),
        "outcome": row["outcome"], "refused_why": row["refused_why"],
        **{k: int(row[k]) for k in ("llm_rounds", "tokens_in", "tokens_out", "tool_calls",
                                    "writes")},
    }
