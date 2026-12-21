"""App DB tests — PostgreSQL users + sessions schema.

These run against a real throwaway container (see ``conftest.postgres_url``)
rather than a fake, so constraint violations, uuid columns and SQL errors are
the real ones. The ``db_conn`` fixture hands over a connection whose tables are
already empty.
"""

from __future__ import annotations

import uuid

import psycopg
import pytest

from agent import db

# ── create_pool guards ──────────────────────────────────────────────


def test_create_pool_rejects_a_sqlite_url() -> None:
    """A project upgrading from a pre-v2.0.0 Cradle still has APP_DB_URL set to a
    sqlite path. That has to fail saying so, not as an unintelligible DSN error.
    """
    with pytest.raises(ValueError, match="PostgreSQL"):
        db.create_pool("sqlite:///./app.db")


def test_create_pool_rejects_an_unset_url() -> None:
    """APP_DB_URL now ships empty, so the unset case is the common one."""
    with pytest.raises(ValueError, match="APP_DB_URL"):
        db.create_pool("   ")


# ── Pool ────────────────────────────────────────────────────────────


def test_create_pool_yields_usable_dict_row_connections(postgres_url: str) -> None:
    """Rows must arrive as mappings: every query in agent.db subscripts by name."""
    pool = db.create_pool(postgres_url, min_size=1, max_size=2)
    try:
        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 AS one")
            row = cur.fetchone()
        assert row is not None
        assert row["one"] == 1
    finally:
        pool.close()


# ── Schema ──────────────────────────────────────────────────────────


def test_init_schema_creates_both_tables(db_conn: db.DbConn) -> None:
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public'"
        )
        names = {row["table_name"] for row in cur.fetchall()}
    assert "users" in names
    assert "sessions" in names


def test_init_schema_is_idempotent(db_conn: db.DbConn) -> None:
    """It runs on every startup, so a second pass must be a no-op, not an error."""
    db.init_schema(db_conn)
    db.init_schema(db_conn)


def test_user_id_is_a_real_uuid_column(db_conn: db.DbConn) -> None:
    """The column is uuid while the public API speaks str — this is the only
    place that distinction is pinned, so a silent revert to TEXT gets caught.
    """
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_name = 'users' AND column_name = 'id'"
        )
        row = cur.fetchone()
    assert row is not None
    assert row["data_type"] == "uuid"


def test_created_at_is_timestamptz(db_conn: db.DbConn) -> None:
    with db_conn.cursor() as cur:
        cur.execute(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_name = 'users' AND column_name = 'created_at'"
        )
        row = cur.fetchone()
    assert row is not None
    assert row["data_type"] == "timestamp with time zone"


# ── User CRUD ───────────────────────────────────────────────────────


def test_create_and_get_user_by_email(db_conn: db.DbConn) -> None:
    created = db.create_user(db_conn, "alice@example.com", "hash1")
    assert created.email == "alice@example.com"
    fetched = db.get_user_by_email(db_conn, "ALICE@example.com")  # case-insensitive
    assert fetched is not None
    assert fetched.id == created.id


def test_create_user_returns_a_string_id(db_conn: db.DbConn) -> None:
    """Callers -- JWT claims, route bodies, the frontend -- deal in strings and
    must never receive a uuid.UUID from this layer.
    """
    created = db.create_user(db_conn, "str@example.com", "h")
    assert isinstance(created.id, str)
    assert uuid.UUID(created.id)  # still a well-formed uuid underneath


def test_create_user_rejects_empty_inputs(db_conn: db.DbConn) -> None:
    with pytest.raises(ValueError):
        db.create_user(db_conn, "", "h")
    with pytest.raises(ValueError):
        db.create_user(db_conn, "e@x.com", "")


def test_create_user_duplicate_raises_unique_violation(db_conn: db.DbConn) -> None:
    db.create_user(db_conn, "alice@example.com", "h1")
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.create_user(db_conn, "alice@example.com", "h2")


def test_get_user_by_email_returns_none_when_missing(db_conn: db.DbConn) -> None:
    assert db.get_user_by_email(db_conn, "nope@example.com") is None


def test_get_user_by_id_round_trip(db_conn: db.DbConn) -> None:
    created = db.create_user(db_conn, "a@x.com", "h")
    fetched = db.get_user_by_id(db_conn, created.id)
    assert fetched is not None
    assert fetched.email == "a@x.com"


def test_get_user_by_id_returns_none_for_an_absent_uuid(db_conn: db.DbConn) -> None:
    assert db.get_user_by_id(db_conn, str(uuid.uuid4())) is None


def test_get_user_by_id_returns_none_for_a_malformed_id(db_conn: db.DbConn) -> None:
    """A garbage `sub` claim in a token is a 401, not a 500 — so a non-uuid id
    reads as "no such user" instead of raising out of the data layer.
    """
    assert db.get_user_by_id(db_conn, "no-such-id") is None


def test_delete_user_removes_row(db_conn: db.DbConn) -> None:
    created = db.create_user(db_conn, "gone@example.com", "h")
    db.delete_user(db_conn, created.id)
    assert db.get_user_by_id(db_conn, created.id) is None


def test_delete_user_missing_id_is_a_noop(db_conn: db.DbConn) -> None:
    db.delete_user(db_conn, str(uuid.uuid4()))


def test_delete_user_malformed_id_is_a_noop(db_conn: db.DbConn) -> None:
    """The register rollback path passes whatever id it was given; a malformed
    one must not turn a 503 into an unhandled data-layer error.
    """
    db.delete_user(db_conn, "no-such-id")


# ── Concurrent startup ──────────────────────────────────────────────


def test_replicas_starting_together_on_an_empty_database_all_start(postgres_url: str) -> None:
    """Every baseline schema, created by four replicas at once. Without the
    advisory locks, PostgreSQL refuses all but one CREATE TABLE IF NOT EXISTS
    with a unique violation on pg_type, and that replica fails to start."""
    import threading

    from psycopg.rows import dict_row

    from agent.authz import schema as authz_schema
    from agent.events import audit

    name = f"race_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(postgres_url, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
    url = postgres_url.rsplit("/", 1)[0] + "/" + name
    errors: list[BaseException] = []
    barrier = threading.Barrier(4)

    def start_replica() -> None:
        try:
            with psycopg.connect(url, row_factory=dict_row) as replica:
                barrier.wait()
                db.init_schema(replica)
                authz_schema.init_schema(replica)
                audit.init_schema(replica)
        except BaseException as err:  # noqa: BLE001 — surfaced by the assert below
            errors.append(err)

    try:
        threads = [threading.Thread(target=start_replica) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert errors == []
    finally:
        with psycopg.connect(postgres_url, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
