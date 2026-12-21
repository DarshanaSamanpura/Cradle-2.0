"""Tests for agent/transactions.py — the unit of work, against real PostgreSQL."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import pytest

from agent import db, transactions
from agent.authz import Permissions, Principal, requires
from agent.authz import capabilities as capabilities_mod
from agent.transactions import connection, transactional
from tests.conftest import ListBus


@pytest.fixture
def pool(db_conn: db.DbConn, postgres_url: str) -> Iterator[db.DbPool]:
    with db_conn.cursor() as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS ledger (entry text)")
        cur.execute("TRUNCATE ledger")
    db_conn.commit()
    p = db.create_pool(postgres_url)
    transactions.install_pool(p)
    try:
        yield p
    finally:
        transactions.install_pool(None)
        p.close()


@pytest.fixture(autouse=True)
def _isolate_declarations() -> Iterator[None]:
    saved = dict(capabilities_mod._DECLARATIONS)
    yield
    capabilities_mod._DECLARATIONS.clear()
    capabilities_mod._DECLARATIONS.update(saved)


ALICE = Principal(id="alice", kind="human").with_permissions(
    Permissions(capabilities=frozenset({"example_ledger:write", "example_ledger:transfer"}))
)


def _entries(conn: db.DbConn) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT entry FROM ledger ORDER BY entry")
        rows = [r["entry"] for r in cur.fetchall()]
    conn.commit()
    return rows


def _write(entry: str) -> None:
    with connection().cursor() as cur:
        cur.execute("INSERT INTO ledger VALUES (%s)", (entry,))


def test_a_returning_function_commits(pool: db.DbPool, db_conn: db.DbConn) -> None:
    @transactional
    def record() -> None:
        _write("a")

    record()
    assert _entries(db_conn) == ["a"]


def test_a_raising_function_rolls_back(pool: db.DbPool, db_conn: db.DbConn) -> None:
    @transactional
    def record() -> None:
        _write("a")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        record()
    assert _entries(db_conn) == []


def test_nested_transactions_join_the_outermost(pool: db.DbPool, db_conn: db.DbConn) -> None:
    """A transfer's debit and credit commit — or roll back — as one."""

    @transactional
    def debit() -> None:
        _write("debit")

    @transactional
    def transfer() -> None:
        debit()
        raise RuntimeError("credit failed")

    with pytest.raises(RuntimeError):
        transfer()
    assert _entries(db_conn) == []


def test_async_functions_are_supported(pool: db.DbPool, db_conn: db.DbConn) -> None:
    @transactional
    async def record() -> str:
        _write("async")
        return "done"

    assert asyncio.run(record()) == "done"
    assert _entries(db_conn) == ["async"]


def test_connection_outside_a_transaction_names_the_decorator() -> None:
    with pytest.raises(RuntimeError, match="@transactional"):
        connection()


def test_no_pool_fails_closed() -> None:
    @transactional
    def record() -> None: ...

    with pytest.raises(RuntimeError, match="no database pool"):
        record()


# ── Events and the transaction ──────────────────────────────────────


def test_events_are_released_only_after_commit(pool: db.DbPool, bus: ListBus) -> None:
    seen_before_commit: list[int] = []

    @requires("example_ledger:write")
    def write(principal: Principal) -> None:
        _write("x")

    @transactional
    def work() -> None:
        write(ALICE)
        seen_before_commit.append(len(bus.published))

    work()
    assert seen_before_commit == [0]
    assert bus.outcomes == [("example_ledger:write", "succeeded")]


def test_a_rollback_publishes_failures_but_no_phantom_successes(
    pool: db.DbPool, db_conn: db.DbConn, bus: ListBus,
) -> None:
    @requires("example_ledger:write")
    def write(principal: Principal) -> None:
        _write("x")

    @requires("example_ledger:transfer")
    @transactional
    def transfer(principal: Principal) -> None:
        write(principal)
        raise RuntimeError("credit failed")

    with pytest.raises(RuntimeError):
        transfer(ALICE)

    assert _entries(db_conn) == []
    assert bus.outcomes == [("example_ledger:transfer", "failed")]


# ── A connection is taken on first use (CRADLE-DECISIONS.md #47) ───────────────


@pytest.fixture
def held(pool: db.DbPool, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """How many connections the pool has handed out and not had back: [count]."""
    count = [0]
    real_get, real_put = pool.getconn, pool.putconn

    def getconn(*args: object, **kwargs: object) -> db.DbConn:
        count[0] += 1
        return real_get(*args, **kwargs)  # type: ignore[arg-type]

    def putconn(conn: db.DbConn) -> None:
        count[0] -= 1
        real_put(conn)

    monkeypatch.setattr(pool, "getconn", getconn)
    monkeypatch.setattr(pool, "putconn", putconn)
    return count


def test_a_unit_takes_no_connection_until_it_queries(held: list[int]) -> None:
    seen: list[tuple[bool, int]] = []

    @transactional
    def slow_then_query() -> None:
        seen.append((transactions.holds_connection(), held[0]))  # the "model call"
        _write("after")
        seen.append((transactions.holds_connection(), held[0]))

    slow_then_query()
    assert seen == [(False, 0), (True, 1)]
    assert held[0] == 0  # returned at the end


def test_a_unit_that_never_queries_never_takes_a_connection(held: list[int]) -> None:
    taken: list[int] = []

    @transactional
    def no_database() -> int:
        taken.append(held[0])
        return 42

    assert no_database() == 42
    assert taken == [0] and held[0] == 0


def test_a_failing_unit_rolls_back_and_returns_its_connection(
    held: list[int], db_conn: db.DbConn,
) -> None:
    @transactional
    def write_then_fail() -> None:
        _write("lost")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        write_then_fail()
    assert _entries(db_conn) == []
    assert held[0] == 0


def test_nested_units_share_the_connection_taken_first(pool: db.DbPool) -> None:
    taken: list[int] = []

    @transactional
    def inner() -> None:
        taken.append(id(connection()))

    @transactional
    def outer() -> None:
        taken.append(id(connection()))
        inner()

    outer()
    assert len(set(taken)) == 1
