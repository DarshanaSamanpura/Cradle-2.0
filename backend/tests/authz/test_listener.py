"""The triggers and the listener, against real PostgreSQL.

Invalidation is what makes the cache correct, so it is tested end to end: a
committed change must reach the cache, a rolled-back one must not, and losing
the listener's connection must leave the cache bypassed rather than stale.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg.rows import dict_row

from agent.authz import Permissions, Principal
from agent.authz import schema as authz_schema
from agent.authz.cache import PermissionCache
from agent.authz.decisions import resolve
from agent.authz.listener import APPLICATION_NAME, CHANNEL, AuthzListener
from agent.db import DbConn
from tests.authz.test_decisions import _capability, _group, _join, _restrict
from tests.events.conftest import wait_until


@pytest.fixture
def listening(postgres_url: str, db_conn: DbConn) -> Iterator[psycopg.Connection]:
    """A raw LISTEN connection, to observe exactly what the triggers send."""
    with psycopg.connect(postgres_url, autocommit=True) as conn:
        conn.execute(f"LISTEN {CHANNEL}")
        yield conn


def _received(conn: psycopg.Connection) -> set[str]:
    return {n.payload for n in conn.notifies(timeout=0.5)}


def _principal(conn: DbConn) -> str:
    pid = str(uuid.uuid4())
    authz_schema.ensure_principal(conn, pid)
    return pid


# ── What the triggers send ──────────────────────────────────────────


def test_a_membership_change_names_the_principal(
    db_conn: DbConn, listening: psycopg.Connection,
) -> None:
    pid = _principal(db_conn)
    group = _group(db_conn, "g", [])
    _received(listening)  # drain setup noise
    _join(db_conn, pid, group)
    assert _received(listening) == {f"principal:{pid}"}


def test_a_principal_row_change_names_the_principal(
    db_conn: DbConn, listening: psycopg.Connection,
) -> None:
    """Its tenant is what a request's Principal is built from."""
    pid = _principal(db_conn)
    _received(listening)
    with db_conn.cursor() as cur:
        cur.execute("UPDATE principals SET tenant_id = %s WHERE id = %s",
                    (uuid.uuid4(), uuid.UUID(pid)))
    db_conn.commit()
    assert _received(listening) == {f"principal:{pid}"}


def test_re_ensuring_an_existing_principal_sends_nothing(
    db_conn: DbConn, listening: psycopg.Connection,
) -> None:
    """Login re-ensures every time; ON CONFLICT DO NOTHING inserts no row, so no
    trigger fires and signing in does not churn every process's cache."""
    pid = _principal(db_conn)
    _received(listening)
    authz_schema.ensure_principal(db_conn, pid)
    assert _received(listening) == set()


def test_a_principal_restriction_names_the_principal(
    db_conn: DbConn, listening: psycopg.Connection,
) -> None:
    pid = _principal(db_conn)
    _received(listening)
    _restrict(db_conn, "principal", pid, "example_employee", denied=["salary"])
    assert _received(listening) == {f"principal:{pid}"}


@pytest.mark.parametrize("change", ["grant", "group_restriction", "retire"])
def test_group_and_capability_changes_mean_everything(
    db_conn: DbConn, listening: psycopg.Connection, change: str,
) -> None:
    capability = _capability(db_conn, "example_employee:read")
    group = _group(db_conn, "g", [])
    _received(listening)
    with db_conn.cursor() as cur:
        if change == "grant":
            cur.execute("INSERT INTO group_functions VALUES (%s, %s)", (group, capability))
        elif change == "group_restriction":
            db_conn.commit()
            _restrict(db_conn, "group", group, "example_employee", denied=["salary"])
        else:
            cur.execute("UPDATE system_functions SET retired_at = now() WHERE id = %s",
                        (capability,))
    db_conn.commit()
    assert _received(listening) == {"*"}


def test_deleting_a_group_reaches_its_members_through_the_cascade(
    db_conn: DbConn, listening: psycopg.Connection,
) -> None:
    pid = _principal(db_conn)
    group = _group(db_conn, "g", [_capability(db_conn, "example_employee:read")])
    _join(db_conn, pid, group)
    _received(listening)
    with db_conn.cursor() as cur:
        cur.execute("DELETE FROM groups WHERE id = %s", (group,))
    db_conn.commit()
    assert _received(listening) == {f"principal:{pid}", "*"}


def test_a_rolled_back_change_sends_nothing(
    db_conn: DbConn, listening: psycopg.Connection,
) -> None:
    pid = _principal(db_conn)
    group = _group(db_conn, "g", [])
    _received(listening)
    with db_conn.cursor() as cur:
        cur.execute("INSERT INTO principal_groups VALUES (%s, %s)", (uuid.UUID(pid), group))
    db_conn.rollback()
    assert _received(listening) == set()


def test_truncate_means_everything(db_conn: DbConn, listening: psycopg.Connection) -> None:
    with db_conn.cursor() as cur:
        cur.execute("TRUNCATE principal_groups")
    db_conn.commit()
    assert "*" in _received(listening)


# ── The listener, end to end ────────────────────────────────────────


@pytest.fixture
def live(postgres_url: str, db_conn: DbConn) -> Iterator[tuple[PermissionCache, AuthzListener]]:
    def load(principal: Principal) -> Permissions:
        with psycopg.connect(postgres_url, row_factory=dict_row) as conn:
            return resolve(conn, principal)

    cache = PermissionCache(load)
    listener = AuthzListener(postgres_url, cache, poll=0.05, health_interval=0.2)
    listener.start()
    try:
        yield cache, listener
    finally:
        listener.stop()


def test_a_revocation_reaches_the_cache(
    db_conn: DbConn, live: tuple[PermissionCache, AuthzListener],
) -> None:
    cache, _ = live
    pid = _principal(db_conn)
    group = _group(db_conn, "readers", [_capability(db_conn, "example_employee:read")])
    _join(db_conn, pid, group)
    alice = Principal(id=pid, kind="human")

    assert cache.resolve(alice).allows("example_employee:read")
    # The setup's own writes notify too, and may evict the first entry as they
    # arrive; once they have settled, lookups are served from memory.
    assert wait_until(lambda: cache.resolve(alice) is not None and cache.hits >= 1)

    with db_conn.cursor() as cur:
        cur.execute("DELETE FROM principal_groups WHERE principal_id = %s", (uuid.UUID(pid),))
    db_conn.commit()

    assert wait_until(lambda: not cache.resolve(alice).allows("example_employee:read"))


def test_losing_the_connection_bypasses_the_cache_until_it_returns(
    db_conn: DbConn, live: tuple[PermissionCache, AuthzListener],
) -> None:
    cache, listener = live
    assert cache.enabled and listener.connected
    someone = Principal(id=_principal(db_conn), kind="human")
    # Creating the principal notifies too; cache once that has settled.
    assert wait_until(lambda: cache.resolve(someone) is not None and len(cache) == 1)

    with db_conn.cursor() as cur:
        cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE application_name = %s", (APPLICATION_NAME,))
    db_conn.commit()

    assert wait_until(lambda: not cache.enabled)
    assert len(cache) == 0
    assert wait_until(lambda: cache.enabled and listener.connected)


def test_a_listener_that_cannot_connect_leaves_the_cache_off() -> None:
    cache = PermissionCache(lambda _p: Permissions())
    listener = AuthzListener("postgresql://nobody@127.0.0.1:1/none", cache, poll=0.05)
    listener.start(wait=0.2)
    try:
        assert not cache.enabled and not listener.connected
    finally:
        listener.stop()
