"""Tests for agent/migrate.py, against the real PostgreSQL container.

Each test points the runner at its own directory of migrations under
``tmp_path`` and starts from an empty ledger. The shared database's real ledger
is saved first and put back afterwards: its migrations really are applied there,
and a ledger that forgot them would make the next test re-apply them. The
shipped migrations themselves are tested against a database of their own.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from agent import db, migrate
from agent.authz import schema as authz_schema
from agent.db import DbConn
from agent.events import audit as audit_schema

_SCRATCH = "schema_migrations, mig_a, mig_b, mig_once"


@pytest.fixture
def conn(db_conn: DbConn) -> Iterator[DbConn]:
    with db_conn.cursor() as cur:
        cur.execute("SELECT version, name, checksum, applied_at FROM schema_migrations")
        saved = cur.fetchall()
    _drop_scratch(db_conn)
    yield db_conn
    db_conn.rollback()
    _drop_scratch(db_conn)
    with db_conn.cursor() as cur:
        cur.execute(migrate._LEDGER)
        cur.executemany("INSERT INTO schema_migrations VALUES (%s, %s, %s, %s)",
                        [tuple(r.values()) for r in saved])
    db_conn.commit()


def _drop_scratch(conn: DbConn) -> None:
    with conn.cursor() as cur:
        cur.execute(f"DROP TABLE IF EXISTS {_SCRATCH}")  # nosec B608
    conn.commit()


def _write(directory: Path, name: str, sql: str) -> None:
    (directory / name).write_text(sql, encoding="utf-8")


def _ledger(conn: DbConn) -> list[str]:
    """Applied versions; empty when a failed first run rolled the ledger back too."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('schema_migrations') AS t")
        row = cur.fetchone()
        if row is None or row["t"] is None:
            return []
        cur.execute("SELECT version FROM schema_migrations ORDER BY version")
        return [row["version"] for row in cur.fetchall()]


def _tables(conn: DbConn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        )
        return {row["table_name"] for row in cur.fetchall()}


# ── Applying ────────────────────────────────────────────────────────


def test_applies_pending_migrations_in_version_order(conn: DbConn, tmp_path: Path) -> None:
    # 0002 depends on 0001's table, so applying out of order would fail.
    _write(tmp_path, "0002_add_column.sql", "ALTER TABLE mig_a ADD COLUMN note TEXT;")
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id INT);")

    assert migrate.apply_migrations(conn, tmp_path) == ["0001", "0002"]
    assert _ledger(conn) == ["0001", "0002"]


def test_a_second_run_applies_nothing(conn: DbConn, tmp_path: Path) -> None:
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id INT);")
    migrate.apply_migrations(conn, tmp_path)

    assert migrate.apply_migrations(conn, tmp_path) == []


def test_only_new_migrations_run_on_a_later_start(conn: DbConn, tmp_path: Path) -> None:
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id INT);")
    migrate.apply_migrations(conn, tmp_path)
    _write(tmp_path, "0002_create_b.sql", "CREATE TABLE mig_b (id INT);")

    assert migrate.apply_migrations(conn, tmp_path) == ["0002"]
    assert {"mig_a", "mig_b"} <= _tables(conn)


def test_non_sql_files_are_ignored(conn: DbConn, tmp_path: Path) -> None:
    _write(tmp_path, "README.md", "not a migration")
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id INT);")

    assert migrate.apply_migrations(conn, tmp_path) == ["0001"]


def test_the_shipped_migrations_apply_on_top_of_the_baseline(fresh_database: str) -> None:
    """The path every deployment takes, fresh or not: baseline DDL, then each
    migration once. A second start applies nothing and refuses nothing."""
    with psycopg.connect(fresh_database, row_factory=dict_row) as fresh:
        for init in (db.init_schema, authz_schema.init_schema, audit_schema.init_schema):
            init(fresh)
        # Cradle's, then the project's own (none in Cradle Core).
        assert migrate.apply_migrations(fresh) == [m.version for m in migrate.discover_all()]
        for init in (db.init_schema, authz_schema.init_schema, audit_schema.init_schema):
            init(fresh)
        assert migrate.apply_migrations(fresh) == []


# ── All or nothing ──────────────────────────────────────────────────


def test_a_failing_migration_rolls_back_the_whole_run(conn: DbConn, tmp_path: Path) -> None:
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id INT);")
    _write(tmp_path, "0002_broken.sql", "ALTER TABLE no_such_table ADD COLUMN x INT;")

    with pytest.raises(migrate.MigrationError, match="0002_broken"):
        migrate.apply_migrations(conn, tmp_path)

    assert "mig_a" not in _tables(conn)
    assert _ledger(conn) == []


# ── Refusals ────────────────────────────────────────────────────────


def test_an_edited_applied_migration_refuses(conn: DbConn, tmp_path: Path) -> None:
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id INT);")
    migrate.apply_migrations(conn, tmp_path)
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id BIGINT);")

    with pytest.raises(migrate.MigrationError, match="changed after it was applied"):
        migrate.apply_migrations(conn, tmp_path)


@pytest.mark.parametrize("applied_with", ["\r\n", "\n"])
def test_line_endings_alone_are_not_an_edit(
    conn: DbConn, tmp_path: Path, applied_with: str
) -> None:
    """Applied from a CRLF copy, started from an LF checkout, or the reverse."""
    lines = ["CREATE TABLE mig_a (id INT);", "CREATE TABLE mig_b (id INT);", ""]
    other = "\n" if applied_with == "\r\n" else "\r\n"
    path = tmp_path / "0001_create.sql"
    path.write_bytes(applied_with.join(lines).encode())
    migrate.apply_migrations(conn, tmp_path)
    path.write_bytes(other.join(lines).encode())

    assert migrate.apply_migrations(conn, tmp_path) == []
    path.write_bytes(applied_with.join(lines).encode())
    assert migrate.apply_migrations(conn, tmp_path) == []


def test_a_ledger_from_raw_bytes_is_restamped_once(conn: DbConn, tmp_path: Path) -> None:
    """A database migrated before the rule holds the raw bytes' checksum."""
    raw = b"CREATE TABLE mig_a (id INT);\r\n"
    (tmp_path / "0001_create_a.sql").write_bytes(raw)
    migrate.apply_migrations(conn, tmp_path)
    with conn.cursor() as cur:
        cur.execute("UPDATE schema_migrations SET checksum = %s",
                    (hashlib.sha256(raw).hexdigest(),))
    conn.commit()
    (tmp_path / "0001_create_a.sql").write_bytes(raw.replace(b"\r\n", b"\n"))

    assert migrate.apply_migrations(conn, tmp_path) == []
    with conn.cursor() as cur:
        cur.execute("SELECT checksum FROM schema_migrations")
        assert [r["checksum"] for r in cur.fetchall()] == [
            migrate.discover(tmp_path)[0].checksum]


def test_an_applied_migration_missing_from_the_code_refuses(
    conn: DbConn, tmp_path: Path
) -> None:
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id INT);")
    migrate.apply_migrations(conn, tmp_path)
    (tmp_path / "0001_create_a.sql").unlink()

    with pytest.raises(migrate.MigrationError, match="does not have"):
        migrate.apply_migrations(conn, tmp_path)


@pytest.mark.parametrize(
    "name", ["1_short.sql", "0001-dash.sql", "0001_Upper.sql", "0001_.sql", "abcd_x.sql"]
)
def test_a_badly_named_file_refuses(tmp_path: Path, name: str) -> None:
    _write(tmp_path, name, "SELECT 1;")
    with pytest.raises(migrate.MigrationError, match="NNNN_"):
        migrate.discover(tmp_path)


def test_a_duplicate_version_refuses(tmp_path: Path) -> None:
    _write(tmp_path, "0001_first.sql", "SELECT 1;")
    _write(tmp_path, "0001_second.sql", "SELECT 1;")
    with pytest.raises(migrate.MigrationError, match="already used"):
        migrate.discover(tmp_path)


# ── Concurrent startup ──────────────────────────────────────────────


def test_replicas_starting_together_apply_each_migration_once(
    conn: DbConn, postgres_url: str, tmp_path: Path
) -> None:
    # No IF NOT EXISTS: a migration applied twice would fail on the second run.
    _write(tmp_path, "0001_create_once.sql", "CREATE TABLE mig_once (id INT);")
    results: list[list[str]] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(4)

    def start_replica() -> None:
        try:
            with psycopg.connect(postgres_url, row_factory=dict_row) as replica:
                barrier.wait()
                results.append(migrate.apply_migrations(replica, tmp_path))
        except BaseException as err:  # noqa: BLE001 — surfaced by the assert below
            errors.append(err)

    threads = [threading.Thread(target=start_replica) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert sorted(results) == [[], [], [], ["0001"]]
    assert _ledger(conn) == ["0001"]


# ── A project's own sequence (agent/migrations/project/, CRADLE-DECISIONS.md #58) ──


def _project(tmp_path: Path) -> Path:
    folder = tmp_path / migrate.PROJECT_SUBDIR
    folder.mkdir()
    return folder


def test_a_project_and_cradle_can_both_have_0001(conn: DbConn, tmp_path: Path) -> None:
    project = _project(tmp_path)
    # The project's migration alters a table Cradle's creates: Cradle's run first.
    _write(project, "0001_add_note.sql", "ALTER TABLE mig_a ADD COLUMN note TEXT;")
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id INT);")

    assert migrate.apply_migrations(conn, tmp_path) == ["0001", "project:0001"]
    assert _ledger(conn) == ["0001", "project:0001"]


def test_a_cradle_upgrade_after_a_project_migration_applies_cleanly(
        conn: DbConn, tmp_path: Path) -> None:
    project = _project(tmp_path)
    _write(tmp_path, "0001_create_a.sql", "CREATE TABLE mig_a (id INT);")
    _write(project, "0001_create_b.sql", "CREATE TABLE mig_b (id INT);")
    migrate.apply_migrations(conn, tmp_path)
    _write(tmp_path, "0002_add_column.sql", "ALTER TABLE mig_a ADD COLUMN note TEXT;")  # upgrade

    assert migrate.apply_migrations(conn, tmp_path) == ["0002"]
    assert migrate.apply_migrations(conn, tmp_path) == []


def test_the_project_sequence_keeps_the_refusals(conn: DbConn, tmp_path: Path) -> None:
    project = _project(tmp_path)
    _write(project, "0001_create_b.sql", "CREATE TABLE mig_b (id INT);")
    migrate.apply_migrations(conn, tmp_path)
    _write(project, "0001_create_b.sql", "CREATE TABLE mig_b (id BIGINT);")
    with pytest.raises(migrate.MigrationError, match="changed after it was applied"):
        migrate.apply_migrations(conn, tmp_path)
    (project / "0001_create_b.sql").unlink()
    with pytest.raises(migrate.MigrationError, match="does not have"):
        migrate.apply_migrations(conn, tmp_path)
    _write(project, "1_bad.sql", "SELECT 1;")
    with pytest.raises(migrate.MigrationError, match="NNNN_"):
        migrate.discover_all(tmp_path)


def test_the_project_folder_is_there_and_well_formed() -> None:
    # Empty in Cradle Core, a project's own migrations in a project — either way
    # every file in it follows the naming rule, and none shares Cradle's prefix.
    project = migrate.MIGRATIONS_DIR / migrate.PROJECT_SUBDIR
    assert (project / "README.md").exists()
    own = migrate.discover(project, migrate.PROJECT_PREFIX)
    assert all(m.version.startswith(migrate.PROJECT_PREFIX) for m in own)
