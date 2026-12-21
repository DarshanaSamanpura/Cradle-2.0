"""Schema migrations — numbered SQL files applied once, in order, at startup.

DERIVED FROM docs/reference/AUTHORIZATION.md §3 ("the first change to an
existing table is the trigger for adopting a migration mechanism").

Until now every schema change was a new table, which ``CREATE TABLE IF NOT
EXISTS`` handles on old and new databases alike. Changing a table that already
exists is different: the baseline DDL is skipped where the table is present, so
an edit to it reaches fresh databases and silently misses every existing one.
Such a change goes here instead.

**The baseline stays frozen.** The ``init_schema`` functions in ``agent/db.py``,
``agent/authz/schema.py`` and ``agent/events/audit.py`` keep creating tables as
they first shipped; everything after that is a file in ``agent/migrations/``.
Fresh and existing databases then take exactly the same path — baseline, then
every migration in order — which is the property that makes this trustworthy.

Deliberately small rather than Alembic: Cradle writes plain SQL on psycopg with
no ORM, and Alembic is built around SQLAlchemy metadata nothing here uses. There
is no "down" step either — a mistake is corrected by the next migration, the way
a ledger is corrected by the next entry.

**Two sequences.** Cradle's own migrations are the files in ``agent/migrations/``;
a project's are in ``agent/migrations/project/``, numbered from ``0001`` on their
own and recorded as ``project:NNNN``, so a Cradle upgrade never collides with a
project's numbers (``CRADLE-DECISIONS.md`` #58). Every pending Cradle migration runs
first, then every pending project one — a project's changes build on Cradle's
tables, never the other way round.

Three refusals, each because carrying on would make the schema something no file
describes: a migration whose file changed after it was applied, a migration the
database has applied but the code does not have, and a file whose name does not
follow ``NNNN_<slug>.sql``.

**Line endings are not a change.** A file's checksum is taken with ``\r\n``
read as ``\n``: git stores migrations with LF and may write them out with
either, so the same commit must hash the same on every checkout. A database
that recorded the checksum of a CRLF copy, or of the raw bytes before this rule,
still matches; its ledger row is rewritten to the normalised checksum in the
same run (``CRADLE-DECISIONS.md`` #80).
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from psycopg import Cursor
from psycopg.rows import DictRow

from agent.db import DbConn

_log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
#: A project's own migrations, beside Cradle's: ``project/NNNN_<slug>.sql``.
PROJECT_SUBDIR = "project"
PROJECT_PREFIX = "project:"

_FILENAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

_LEDGER = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


class MigrationError(RuntimeError):
    """The migrations cannot be applied; startup must not continue."""


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    #: Bytes, not str: psycopg accepts bytes as a query, and a file's contents
    #: are never a literal string the type checker could vouch for anyway.
    sql: bytes
    checksum: str
    #: Checksums an older ledger may hold for this same text: the raw bytes, and
    #: the text with CRLF line endings. Matched, they are rewritten to ``checksum``.
    also: frozenset[str] = frozenset()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _migration(version: str, name: str, sql: bytes) -> Migration:
    lf = sql.replace(b"\r\n", b"\n")
    also = frozenset({_sha(sql), _sha(lf.replace(b"\n", b"\r\n"))}) - {_sha(lf)}
    return Migration(version, name, sql, _sha(lf), also)


def discover(directory: Path = MIGRATIONS_DIR, prefix: str = "") -> list[Migration]:
    """Every migration in ``directory``, in version order. Non-``.sql`` files are
    ignored, and so are subfolders. ``prefix`` marks the project's sequence."""
    found: dict[str, Migration] = {}
    for path in sorted(directory.glob("*.sql")):
        match = _FILENAME.match(path.name)
        if match is None:
            raise MigrationError(
                f"{path.name}: migration files are named NNNN_<lowercase_slug>.sql"
            )
        number, name = match.groups()
        version = prefix + number
        if version in found:
            raise MigrationError(
                f"{path.name}: version {version} is already used by {found[version].name}"
            )
        found[version] = _migration(version, name, path.read_bytes())
    return [found[v] for v in sorted(found)]


def discover_all(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    """Cradle's migrations in order, then the project's (``project/``) in order."""
    project = directory / PROJECT_SUBDIR
    own = discover(project, PROJECT_PREFIX) if project.is_dir() else []
    return [*discover(directory), *own]


def apply_migrations(conn: DbConn, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply every pending migration, all or nothing. Returns the versions applied.

    One transaction holds an advisory lock for the whole run, so replicas
    starting together queue rather than race, and the second finds nothing left
    to do. A failure rolls back every migration in the run along with its ledger
    rows, so the database is never left half way between two versions.
    """
    migrations = discover_all(directory)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext('cradle_migrations'))")
            cur.execute(_LEDGER)
            cur.execute("SELECT version, checksum FROM schema_migrations")
            applied = {row["version"]: row["checksum"] for row in cur.fetchall()}
            _restamp(cur, _check_history(migrations, applied))
            pending = [m for m in migrations if m.version not in applied]  # Cradle's first
            for migration in pending:
                _apply_one(cur, migration)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    for migration in pending:
        _log.info("schema migration applied — %s_%s", migration.version, migration.name)
    return [m.version for m in pending]


def _check_history(migrations: list[Migration], applied: dict[str, str]) -> list[Migration]:
    """Refuse a history no file describes; return the applied migrations whose
    ledger holds an older checksum of the same text, to be restamped."""
    on_disk = {m.version: m for m in migrations}
    unknown = sorted(set(applied) - set(on_disk))
    if unknown:
        raise MigrationError(
            f"the database has applied migration(s) {', '.join(unknown)} that this code "
            "does not have — it was migrated by a newer version, or a file was deleted"
        )
    restamp = []
    for version, checksum in applied.items():
        migration = on_disk[version]
        if checksum in migration.also:
            restamp.append(migration)
        elif checksum != migration.checksum:
            raise MigrationError(
                f"migration {version}_{migration.name} changed after it was "
                "applied — correct it with a new migration instead of editing this one"
            )
    return restamp


def _restamp(cur: Cursor[DictRow], migrations: list[Migration]) -> None:
    for migration in migrations:
        cur.execute("UPDATE schema_migrations SET checksum = %s WHERE version = %s",
                    (migration.checksum, migration.version))
        _log.info("schema migration %s_%s: checksum restamped without line endings",
                  migration.version, migration.name)


def _apply_one(cur: Cursor[DictRow], migration: Migration) -> None:
    try:
        cur.execute(migration.sql)
    except Exception as err:
        raise MigrationError(
            f"migration {migration.version}_{migration.name} failed: {err}"
        ) from err
    cur.execute(
        "INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
        (migration.version, migration.name, migration.checksum),
    )
