"""App database — PostgreSQL-backed users and sessions.

psycopg 3, no SQLAlchemy and no ORM — keeping starter deps light, the same
reason this module was plain ``sqlite3`` before Cradle v2.0.0. The schema
below is idempotent DDL applied once at startup, and is frozen as first
shipped: a change to these tables is a numbered migration in
``agent/migrations/`` (``agent/migrate.py``, ``CRADLE-DECISIONS.md`` #26).

Connections come from a ``psycopg_pool.ConnectionPool`` built once per process
in ``agent/server.py``'s lifespan and handed to route handlers through
``Depends(get_db_conn)`` (see ``agent/routes/dependencies.py``). Nothing in
here opens a connection of its own per call: against a local file that was
free, but against a network database it costs a TCP round trip and an auth
handshake on every request.

Ids are ``uuid`` columns in the database but ``str`` across this module's
public API, so callers -- JWT claims, route bodies, the frontend -- keep
dealing in strings and never learn the column type. Conversion happens here,
at the boundary, and a malformed id reads as "no such row" rather than
raising, because a garbage ``sub`` claim in a token is a 401, not a 500.

This module ships only what a per-user agent needs to authenticate: ``users``
and ``sessions``. The authorization tables live in ``agent/authz/schema.py`` and
the audit log in ``agent/events/audit.py`` — same database, separate concerns.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import psycopg
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

# Every connection this module hands out is opened with the dict_row factory (see
# create_pool), so rows are mappings, not tuples. Spelling that in the type stops
# a caller -- and mypy -- from assuming tuple indexing works.
# Plain assignment rather than a PEP 695 `type` alias: FastAPI resolves a
# handler's annotations at runtime, and a lazily-evaluated alias object is not
# something it can inspect the way it can a parameterised class.
DbConn = psycopg.Connection[DictRow]
DbPool = ConnectionPool[DbConn]

# ── Pool ────────────────────────────────────────────────────────────

_SQLITE_URL_HINT = (
    "APP_DB_URL points at SQLite, but the app database is PostgreSQL from "
    "Cradle v2.0.0 onward. Set a postgresql:// URL -- see backend/.env.example, "
    "and docs/guides/UPGRADING-CRADLE.md if this project predates v2.0.0."
)


def create_pool(url: str, *, min_size: int = 1, max_size: int = 10) -> DbPool:
    """Open a connection pool for ``url``.

    ``open=True`` is passed explicitly for two reasons: it connects eagerly, so
    an unreachable database or a bad URL fails at startup where the traceback
    names the cause instead of on some later user request; and psycopg_pool
    deprecates being opened implicitly, which is what omitting the argument
    does.

    ``min_size`` is 1 rather than the library default of 4 -- a starter agent
    should not hold four idle connections against someone's database before it
    has served a single request.
    """
    if not url.strip():
        raise ValueError(
            "APP_DB_URL is not set. Per-user mode needs a PostgreSQL connection "
            "string -- see backend/.env.example, or run `make init`."
        )
    if url.startswith("sqlite"):
        raise ValueError(_SQLITE_URL_HINT)
    return ConnectionPool(
        url,
        min_size=min_size,
        max_size=max_size,
        kwargs={"row_factory": dict_row},
        open=True,
    )


# ── Schema ──────────────────────────────────────────────────────────

_SCHEMA = """
-- Replicas starting together on an empty database would otherwise race on
-- CREATE TABLE IF NOT EXISTS, which PostgreSQL can refuse with a unique
-- violation on pg_type — found starting two pods at once. Held until commit.
SELECT pg_advisory_xact_lock(hashtext('cradle_app_schema'));
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
    token_id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id),
    issued_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);
"""


def init_schema(conn: DbConn) -> None:
    """Create the tables if they are absent. Idempotent, and cheap enough to
    run at every startup -- but not per request, which is what the previous
    sqlite version did.
    """
    with conn.cursor() as cur:
        cur.execute(_SCHEMA)
    conn.commit()


# ── User dataclass + CRUD ───────────────────────────────────────────


@dataclass(frozen=True)
class User:
    id: str
    email: str
    password_hash: str


def _as_uuid(value: str) -> uuid.UUID | None:
    """Parse an id coming from outside. ``None`` when it is not a UUID at all."""
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return None


def _row_to_user(row: DictRow) -> User:
    return User(
        id=str(row["id"]),
        email=str(row["email"]),
        password_hash=str(row["password_hash"]),
    )


def create_user(conn: DbConn, email: str, password_hash: str) -> User:
    """Insert a user. Raises ``psycopg.errors.UniqueViolation`` on a duplicate email."""
    if not email or not password_hash:
        raise ValueError("email and password_hash are required")
    user_id = uuid.uuid4()
    normalized = email.lower().strip()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO users (id, email, password_hash) VALUES (%s, %s, %s)",
            (user_id, normalized, password_hash),
        )
    conn.commit()
    return User(id=str(user_id), email=normalized, password_hash=password_hash)


def get_user_by_email(conn: DbConn, email: str) -> User | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, email, password_hash FROM users WHERE email = %s",
            (email.lower().strip(),),
        )
        row = cur.fetchone()
    return None if row is None else _row_to_user(row)


def get_user_by_id(conn: DbConn, user_id: str) -> User | None:
    parsed = _as_uuid(user_id)
    if parsed is None:
        return None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, email, password_hash FROM users WHERE id = %s", (parsed,)
        )
        row = cur.fetchone()
    return None if row is None else _row_to_user(row)


def delete_user(conn: DbConn, user_id: str) -> None:
    """Delete a user row. No-op if ``user_id`` does not exist or is not a UUID.

    Used to roll back ``create_user`` when a post-creation step (fabric
    seeding) fails, so the email stays free to retry instead of existing
    without ever being fully set up.
    """
    parsed = _as_uuid(user_id)
    if parsed is None:
        return
    with conn.cursor() as cur:
        cur.execute("DELETE FROM users WHERE id = %s", (parsed,))
    conn.commit()
