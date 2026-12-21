"""Tests for agent/events/retention.py — against the real PostgreSQL container."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest

from agent import db, transactions
from agent.events.retention import expire_audit

NOW = datetime(2026, 10, 5, 12, tzinfo=UTC)


@pytest.fixture
def pool(db_conn: db.DbConn, postgres_url: str) -> Iterator[db.DbPool]:
    """A pool over emptied tables, installed for ``@transactional``."""
    p = db.create_pool(postgres_url)
    transactions.install_pool(p)
    try:
        yield p
    finally:
        transactions.install_pool(None)
        p.close()


def _audit(conn: db.DbConn, *ages_in_days: float) -> None:
    with conn.cursor() as cur:
        for age in ages_in_days:
            cur.execute(
                "INSERT INTO audit_log (event_id, event_key, capability, outcome, actor_id, "
                "actor_kind, acting_for, entity_type, source, occurred_at) VALUES "
                "(%s, 'example_invoice.read.succeeded', 'example_invoice:read', 'succeeded', 'a', 'human', "
                "'a', 'example_invoice', 'test', %s)",
                (uuid.uuid4(), NOW - timedelta(days=age)))
    conn.commit()


def _ages(conn: db.DbConn) -> list[int]:
    with conn.cursor() as cur:
        cur.execute("SELECT occurred_at FROM audit_log ORDER BY occurred_at")
        ages = [(NOW - r["occurred_at"]).days for r in cur.fetchall()]
    conn.commit()
    return ages


def test_records_older_than_the_period_are_deleted(
    pool: db.DbPool, db_conn: db.DbConn,
) -> None:
    _audit(db_conn, 400, 366, 364, 10)
    assert expire_audit(365, batch=100, now=NOW) == 2
    assert _ages(db_conn) == [364, 10]


def test_a_backlog_is_cleared_in_batches_in_one_tick(
    pool: db.DbPool, db_conn: db.DbConn,
) -> None:
    _audit(db_conn, *[30 + i for i in range(7)], 1)
    assert expire_audit(7, batch=3, now=NOW) == 7
    assert _ages(db_conn) == [1]


@pytest.mark.parametrize("days", [0, -1])
def test_zero_keeps_everything(pool: db.DbPool, db_conn: db.DbConn, days: int) -> None:
    _audit(db_conn, 10_000)
    assert expire_audit(days, batch=100, now=NOW) == 0
    assert _ages(db_conn) == [10_000]

