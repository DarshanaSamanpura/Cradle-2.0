"""Tests for agent/authz/example_ledger.py, against the real PostgreSQL container."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest

from agent.authz import ledger
from agent.authz import schema as authz_schema
from agent.db import DbConn
from agent.server import create_app
from agent.settings import Settings


def test_periods_are_the_utc_day_iso_week_and_month() -> None:
    starts = ledger.period_starts(datetime(2026, 10, 8, 23, 30, tzinfo=UTC))  # a Thursday
    assert starts == {"day": date(2026, 10, 8), "week": date(2026, 10, 5),
                      "month": date(2026, 10, 1)}


@pytest.fixture
def colombo() -> Iterator[None]:
    ledger.configure("Asia/Colombo")
    yield
    ledger.configure("UTC")


@pytest.mark.usefixtures("colombo")
def test_periods_follow_the_business_time_zone() -> None:
    """00:30 on Monday in Colombo is still Sunday in UTC: the new day and week
    have begun there (CRADLE-DECISIONS.md #71, the pilot's budget observation)."""
    starts = ledger.period_starts(datetime(2026, 10, 11, 19, 0, tzinfo=UTC))
    assert starts == {"day": date(2026, 10, 12), "week": date(2026, 10, 12),
                      "month": date(2026, 10, 1)}
    month_end = ledger.period_starts(datetime(2026, 10, 31, 20, 0, tzinfo=UTC))  # 01:30 on 1 Nov
    assert month_end["month"] == date(2026, 11, 1)


def test_the_business_time_zone_is_set_at_startup(per_user_settings: Settings) -> None:
    try:
        create_app(per_user_settings.model_copy(update={"business_timezone": "Asia/Colombo"}))
        assert ledger.period_starts(datetime(2026, 10, 11, 19, 0, tzinfo=UTC))["day"] == date(2026, 10, 12)
    finally:
        ledger.configure("UTC")


def _agent_seat(conn: DbConn) -> str:
    creator, seat = str(uuid.uuid4()), str(uuid.uuid4())
    authz_schema.ensure_principal(conn, creator)
    with conn.cursor() as cur:
        cur.execute("INSERT INTO principals (id, kind) VALUES (%s, 'position')", (seat,))
        cur.execute("INSERT INTO positions (id, title, created_by) VALUES (%s, 'Root', %s)",
                    (seat, creator))
    conn.commit()
    return seat


def test_amounts_accumulate_in_every_period(db_conn: DbConn) -> None:
    seat = _agent_seat(db_conn)
    with db_conn.cursor() as cur:
        assert ledger.lock_and_read(cur, seat, ["prepared_total"], ["prepared_total", "sent"]) == {
            p: {"prepared_total": 0.0, "sent": 0.0} for p in ("day", "week", "month")}
        ledger.add(cur, seat, {"prepared_total": 1200.5})
        ledger.add(cur, seat, {"prepared_total": 800.0, "sent": 1.0})
        totals = ledger.lock_and_read(cur, seat, [], ["prepared_total", "sent"])
    db_conn.commit()
    assert totals["week"] == {"prepared_total": 2000.5, "sent": 1.0}
    assert totals["day"] == totals["week"] == totals["month"]


def test_a_rolled_back_amount_is_never_counted(db_conn: DbConn) -> None:
    seat = _agent_seat(db_conn)
    with db_conn.cursor() as cur:
        ledger.add(cur, seat, {"prepared_total": 999.0})
    db_conn.rollback()
    with db_conn.cursor() as cur:
        assert ledger.lock_and_read(cur, seat, [], ["prepared_total"])["week"] == {
            "prepared_total": 0.0}
