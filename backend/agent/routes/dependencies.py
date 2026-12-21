"""Shared FastAPI dependency providers for agent/routes/*.

Route handlers read app-scoped resources (Settings, the chat handler, the
fabric seeder) via ``Depends`` rather than by closing over them in a
factory function. That keeps every handler a plain top-level function —
each scored independently by ruff's mccabe check — instead of a closure
nested inside `create_app()`, which is what made the original single-file
`server.py` fail its own complexity gate. See `backend/CLAUDE.md`.

``agent/server.py`` stashes the actual instances on ``app.state`` once,
at app-creation time.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

from fastapi import Request

from agent.chat import ChatHandler
from agent.db import DbConn, DbPool
from agent.settings import Settings

SeedFn = Callable[..., dict[str, Any]]


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_handler(request: Request) -> ChatHandler:
    return request.app.state.handler


def get_seed_fn(request: Request) -> SeedFn:
    return request.app.state.seed_fn


def get_db_pool(request: Request) -> DbPool:
    """The app-database connection pool.

    Only per-user mode has an app database, so ``app.state.db_pool`` is None in
    single-fabric mode. Reaching this with no pool means a route needing the
    database got mounted in single-fabric mode, which ``create_router`` exists
    to prevent -- a wiring bug, not anything a request can cause.
    """
    pool = request.app.state.db_pool
    if pool is None:
        raise RuntimeError(
            "app database pool is not configured: single-fabric mode has no app "
            "database, so no route mounted in that mode may depend on one"
        )
    return pool


def get_db_conn(request: Request) -> Iterator[DbConn]:
    """Lease one pooled connection for the duration of a single request.

    A generator dependency, so the connection returns to the pool once the
    response is sent -- including when the handler raises.
    """
    with get_db_pool(request).connection() as conn:
        yield conn
