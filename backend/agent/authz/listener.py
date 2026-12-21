"""The listener — how a database change reaches the in-memory permission cache.

DERIVED FROM docs/reference/AUTHORIZATION.md §2 and docs/decisions/CRADLE-DECISIONS.md #5.

One per process: a thread holding one dedicated autocommit connection that runs
``LISTEN cradle_authz`` and hands every message to ``PermissionCache.evict``.
Every replica and every uvicorn worker runs its own, so one committed change
evicts the entry everywhere.

**Its connection state is the cache's trust.** The cache is enabled only once
``LISTEN`` has succeeded, and cleared and disabled the moment the connection
fails — ``pg_notify`` stores nothing, so whatever was sent while disconnected is
lost for good. It then reconnects with backoff and re-enables from empty.

A dedicated connection rather than one from the pool: it is held for the life of
the process, blocked waiting for messages, which would permanently shrink the
pool. It also cannot pass through PgBouncer in transaction-pooling mode — a
deployment using that points ``APP_DB_URL`` for this at PostgreSQL directly, or
sets ``AUTHZ_CACHE_SIZE=0``.

A quiet connection is probed every ``health_interval`` seconds, because a
dropped TCP connection can otherwise look exactly like a quiet period — the one
failure this design cannot afford to miss.
"""

from __future__ import annotations

import logging
import threading
import time

import psycopg
from psycopg import sql

from agent.authz.cache import PermissionCache

log = logging.getLogger(__name__)

CHANNEL = "cradle_authz"
#: How the listener shows up in pg_stat_activity, for anyone counting connections.
APPLICATION_NAME = "cradle-authz-listener"


class AuthzListener:
    def __init__(
        self,
        url: str,
        cache: PermissionCache,
        *,
        poll: float = 0.5,
        health_interval: float = 5.0,
        max_backoff: float = 30.0,
    ) -> None:
        self._url = url
        self._cache = cache
        self._poll = poll
        self._health_interval = health_interval
        self._max_backoff = max_backoff
        self._stop = threading.Event()
        self._connected = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def start(self, *, wait: float = 5.0) -> None:
        """Start listening. Waits up to ``wait`` seconds for the first connection
        so the cache is warm-capable from the first request; if it does not come,
        the process still starts, uncached, and keeps trying."""
        self._thread = threading.Thread(target=self._run, name="authz-listener", daemon=True)
        self._thread.start()
        if not self._connected.wait(wait):
            log.error("authz listener not connected after %.1fs — permissions uncached "
                      "until it is", wait)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
        self._cache.disable()

    def _run(self) -> None:
        backoff = self._poll
        while not self._stop.is_set():
            try:
                self._listen()
            except psycopg.Error:
                log.exception("authz listener lost its connection — permissions uncached")
            finally:
                was_connected = self._connected.is_set()
                self._connected.clear()
                self._cache.disable()
            # A connection that worked and then dropped retries promptly; one
            # that keeps failing backs off, so an outage is not hammered.
            delay = self._poll if was_connected else backoff
            self._stop.wait(delay)
            backoff = min(delay * 2, self._max_backoff)

    def _listen(self) -> None:
        with psycopg.connect(self._url, autocommit=True, application_name=APPLICATION_NAME) as conn:
            conn.execute(sql.SQL("LISTEN {}").format(sql.Identifier(CHANNEL)))
            # Enabled only now: anything changed before this moment is either in
            # the database, which an empty cache reads, or in a message we get.
            self._cache.enable()
            self._connected.set()
            log.info("authz listener connected — permissions cached")
            last_probe = time.monotonic()
            while not self._stop.is_set():
                for note in conn.notifies(timeout=self._poll):
                    self._cache.evict(note.payload)
                if time.monotonic() - last_probe >= self._health_interval:
                    conn.execute("SELECT 1")
                    last_probe = time.monotonic()
