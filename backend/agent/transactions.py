"""``@transactional`` — a unit of work, declared rather than written.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Transactions are an aspect
too", "Durability: direct publish, deliberately").

``@requires`` is around-advice for authorization and emission; this is the same
idea for the transaction. The decorated function runs with a connection that
commits when it returns and rolls back when it raises, and every event emitted
inside it is held until that outcome is known:

* **commit** — held events are published, after the commit, so no subscriber
  hears about work that is not yet durable;
* **rollback** — held *successes* are discarded, because publishing them would
  be evidence of something that never happened; *failures* are still
  published, because the failure was real.

Nested ``@transactional`` calls join the outermost transaction — only the
outermost knows whether the work finally committed — so a transfer that calls a
debit and a credit capability commits, or rolls back, as one.

Order with ``@requires`` does not matter. Inside it (``@requires`` outermost),
the commit has happened before ``@requires`` emits; outside it, ``@requires``
emits into the held buffer and is released after the commit. Both are correct.

The connection is ambient — ``connection()`` — which the principal deliberately
is not. The difference is which way forgetting fails: a service that forgets its
principal would fail *open*, one that reaches for a connection outside a
transaction fails *closed*, with an error naming the missing decorator.

**The connection is taken on first use, not when the unit opens.** A unit that
does slow work before its first query — the approval classifier's model call in
``post_message`` — holds no pool slot, lock or snapshot while it waits
(CRADLE-DECISIONS.md #47). Work that needs no database at all never takes one. Once
taken, the connection is held to the end of the unit, as before.
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from agent.db import DbConn, DbPool
from agent.events.emission import held_until_commit

_pool: DbPool | None = None


class _Unit:
    """One open unit of work: its pool, and its connection once one is taken."""

    __slots__ = ("conn", "pool")

    def __init__(self, pool: DbPool) -> None:
        self.pool = pool
        self.conn: DbConn | None = None


_current: ContextVar[_Unit | None] = ContextVar("cradle_transaction", default=None)


def install_pool(pool: DbPool | None) -> None:
    """Make ``pool`` the one transactions draw from. Called from the app lifespan."""
    global _pool
    _pool = pool


def available() -> bool:
    """Whether a pool is installed — per-user mode with a database."""
    return _pool is not None


def connection() -> DbConn:
    """The current transaction's connection, taken from the pool on first use.
    Raises outside ``@transactional``."""
    unit = _current.get()
    if unit is None:
        raise RuntimeError(
            "no transaction is active — decorate the service function with "
            "@transactional (agent/transactions.py)"
        )
    if unit.conn is None:
        unit.conn = unit.pool.getconn()
    return unit.conn


def in_unit_of_work() -> bool:
    """Whether a unit of work is open, connection taken or not."""
    return _current.get() is not None


def holds_connection() -> bool:
    """Whether the current unit of work has taken a connection yet."""
    unit = _current.get()
    return unit is not None and unit.conn is not None


@contextmanager
def unit_of_work() -> Iterator[None]:
    """A transaction as a ``with`` block — joining the current one if there is one.
    What ``@transactional`` uses; public for the limit check in ``@requires``,
    which must lock the ledger in the same transaction as the action."""
    if _current.get() is not None:
        yield  # join the outermost transaction
        return
    if _pool is None:
        raise RuntimeError("no database pool installed — @transactional needs per-user mode")
    unit = _Unit(_pool)
    with held_until_commit():
        token = _current.set(unit)
        try:
            yield
            if unit.conn is not None:
                unit.conn.commit()
        except BaseException:
            if unit.conn is not None:
                unit.conn.rollback()
            raise
        finally:
            _current.reset(token)
            if unit.conn is not None:
                unit.pool.putconn(unit.conn)


def transactional[F: Callable[..., Any]](func: F) -> F:
    """Run ``func`` in a transaction, releasing its events only after commit."""
    if inspect.iscoroutinefunction(func):

        @functools.wraps(func)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            with unit_of_work():
                return await func(*args, **kwargs)

        return async_wrapper  # type: ignore[return-value]

    @functools.wraps(func)
    def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
        with unit_of_work():
            return func(*args, **kwargs)

    return sync_wrapper  # type: ignore[return-value]
