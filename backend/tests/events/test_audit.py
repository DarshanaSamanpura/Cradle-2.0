"""Tests for agent/events/audit.py — against the real PostgreSQL container."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import psycopg
import pytest

from agent import db
from agent.events import (
    Actor,
    AuditRecord,
    AuditTransformer,
    InMemoryEventBus,
    PostgresAuditSink,
    audit_subscriber,
    make_audit_sink,
)
from agent.events import audit as audit_mod
from tests.events.conftest import FAST, make_event, system, wait_until


@pytest.fixture
def pool(db_conn: db.DbConn, postgres_url: str) -> Iterator[db.DbPool]:
    """A pool over emptied tables — ``db_conn`` does the resetting."""
    p = db.create_pool(postgres_url)
    try:
        yield p
    finally:
        p.close()


def _rows(conn: db.DbConn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM audit_log ORDER BY occurred_at")
        rows = cur.fetchall()
    conn.commit()
    return rows


AGENT = Actor(id="buddy", kind="agent", acting_for="alice")
EMPLOYEE = {"id": "e1", "name": "Ada", "department": "finance", "salary": 135_000}


def _record(event: object, fields: tuple[str, ...] = ()) -> AuditRecord:
    return AuditTransformer(lambda _capability: fields)(event)  # type: ignore[arg-type]


# ── The transformer: allow-list only ────────────────────────────────


def test_the_transformer_keeps_the_header_and_no_body_by_default() -> None:
    record = _record(make_event("example_employee:get", body=EMPLOYEE, entity_id="e1", actor=AGENT,
                                correlation_id="req-1"))
    assert (record.actor_id, record.acting_for, record.entity_id) == ("buddy", "alice", "e1")
    assert (record.event_key, record.correlation_id, record.source) == (
        "example_employee.get.succeeded", "req-1", "tests.fixture",
    )
    assert record.details is None


def test_only_declared_fields_reach_the_audit_record() -> None:
    """A field added to a return value later must not reach an append-only table
    without someone deciding it should."""
    record = _record(make_event(body=EMPLOYEE), fields=("department", "not_in_body"))
    assert record.details == {"department": "finance"}


def test_a_list_result_is_counted_not_copied() -> None:
    """How many rows came back is what reveals a bulk pull."""
    record = _record(make_event(body=[EMPLOYEE] * 250), fields=("department",))
    assert (record.result_count, record.details) == (250, None)


# ── The PostgreSQL sink ─────────────────────────────────────────────


def test_an_event_becomes_one_row(pool: db.DbPool, db_conn: db.DbConn) -> None:
    event = make_event("example_employee:get", body=EMPLOYEE, actor=AGENT, entity_id="e1",
                       tenant_id="t1", correlation_id="req-1")
    PostgresAuditSink(pool).record(_record(event, fields=("department",)))

    [row] = _rows(db_conn)
    assert str(row["event_id"]) == event.header.id
    assert row["event_key"] == "example_employee.get.succeeded"
    assert (row["actor_id"], row["acting_for"], row["entity_id"]) == ("buddy", "alice", "e1")
    assert (row["correlation_id"], row["source"]) == ("req-1", "tests.fixture")
    assert row["details"] == {"department": "finance"}
    assert row["occurred_at"] == event.header.occurred_at


def test_recording_is_idempotent(pool: db.DbPool, db_conn: db.DbConn) -> None:
    """Every bus delivers at least once, so the same event may arrive twice."""
    sink, record = PostgresAuditSink(pool), _record(make_event())
    sink.record(record)
    sink.record(record)

    assert len(_rows(db_conn)) == 1


def test_the_audit_log_rejects_updates(pool: db.DbPool, db_conn: db.DbConn) -> None:
    PostgresAuditSink(pool).record(_record(make_event()))

    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        with db_conn.cursor() as cur:
            cur.execute("UPDATE audit_log SET outcome = 'failed'")
    db_conn.rollback()


def test_init_schema_is_idempotent(db_conn: db.DbConn) -> None:
    audit_mod.init_schema(db_conn)
    audit_mod.init_schema(db_conn)


def test_audit_subscribes_like_any_other_consumer(pool: db.DbPool, db_conn: db.DbConn) -> None:
    bus = InMemoryEventBus(policy=FAST)
    bus.subscribe(system("audit", audit_subscriber(PostgresAuditSink(pool), AuditTransformer())))
    bus.start()
    events = [make_event(body=[EMPLOYEE]), make_event(outcome="failed", failure="NotPermitted")]
    for event in events:
        bus.publish(event)
    try:
        assert wait_until(lambda: len(_rows(db_conn)) == 2)
    finally:
        bus.close()
    assert [r["result_count"] for r in _rows(db_conn)] == [1, None]


# ── Selecting the sink ──────────────────────────────────────────────


def test_postgres_is_selected_when_there_is_a_pool(pool: db.DbPool) -> None:
    assert isinstance(make_audit_sink("postgres", pool), PostgresAuditSink)


def test_no_pool_means_no_sink_and_says_why(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="agent.events"):
        assert make_audit_sink("postgres", None) is None
    assert "single-fabric" in caplog.text


def test_turning_audit_off_is_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="agent.events"):
        assert make_audit_sink("none", None) is None
    assert "not being audited" in caplog.text


def test_an_unknown_sink_is_refused() -> None:
    with pytest.raises(ValueError, match="AUDIT_SINK"):
        make_audit_sink("elasticsearch", None)
