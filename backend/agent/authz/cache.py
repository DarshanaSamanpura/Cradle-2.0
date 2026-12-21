"""Principals and their permissions, held in memory and forgotten the moment the
database says they changed.

DERIVED FROM docs/reference/AUTHORIZATION.md §2 ("resolved on demand, invalidated
on change") and docs/decisions/CRADLE-DECISIONS.md #5.

Every request needs the caller's principal row (kind, owner, tenant) and
permissions, and every event delivery needs a subscriber's. They almost never
change, so re-deriving them each time — four queries — is waste. This keeps both
in the process's memory, filled on first use:

* **principal rows**, keyed by principal id — what a request's ``Principal`` is
  built from, so its tenant comes from the database and not from a token;
* **permissions**, keyed by the principal they belong to (``acts_for``), so a
  Buddy shares its owner's entry, everyone acting in a seat shares the seat's,
  and invalidating the owner or the seat covers them all;
* **holdings**, keyed by holder — the seats a principal holds now, which every
  request checks its chosen seat against.

**What keeps it correct is the invalidation, not the cache.** Triggers on the
authorization tables ``pg_notify`` on commit; ``listener.py`` receives the
message in every process and calls ``evict``. Two rules make that safe:

* **Disabled unless invalidation is live.** The cache starts disabled and is
  disabled again the moment the listener loses its connection — a message sent
  while nobody listened is gone, so anything cached then is untrustworthy. While
  disabled every lookup goes to the database: slower, never wrong.
* **A lookup racing an invalidation does not store.** A lookup reads the
  database, then stores. If an invalidation lands between the two, the result
  may predate the change, so it is returned — it was correct when read — but
  not kept. A generation counter, bumped by every invalidation, detects that.

``max_size=0`` never stores anything: every lookup reads the database. That is
``AUTHZ_CACHE_SIZE=0``, for deployments that cannot run the listener.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from typing import TypeVar

from agent.authz.permissions import Permissions
from agent.authz.principal import Principal

log = logging.getLogger(__name__)

PermissionLoader = Callable[[Principal], Permissions]
PrincipalLoader = Callable[[str], Principal | None]
HoldingsLoader = Callable[[str], frozenset[str]]

#: The payload meaning "anything may have changed" — a group or capability edit.
EVERYTHING = "*"
_PRINCIPAL_PREFIX = "principal:"

V = TypeVar("V")


def _key(principal_id: str) -> str:
    """Canonical form, so the id in a JWT and the id from a trigger compare equal."""
    try:
        return str(uuid.UUID(principal_id))
    except ValueError:
        return principal_id


class PermissionCache:
    """Bounded, invalidatable maps from principal id to row and to ``Permissions``."""

    def __init__(
        self,
        load_permissions: PermissionLoader,
        load_principal: PrincipalLoader | None = None,
        *,
        load_holdings: HoldingsLoader | None = None,
        max_size: int = 10_000,
    ) -> None:
        if max_size < 0:
            raise ValueError("max_size cannot be negative — 0 means no caching")
        self._load_permissions = load_permissions
        self._load_principal = load_principal
        self._load_holdings = load_holdings
        self._max_size = max_size
        self._permissions: OrderedDict[str, Permissions] = OrderedDict()
        self._principals: OrderedDict[str, Principal] = OrderedDict()
        self._holdings: OrderedDict[str, frozenset[str]] = OrderedDict()
        self._generation = 0
        self._enabled = False
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @property
    def enabled(self) -> bool:
        return self._enabled

    def __len__(self) -> int:
        return len(self._permissions) + len(self._principals) + len(self._holdings)

    def resolve(self, principal: Principal) -> Permissions:
        """This principal's permissions — from memory when trustworthy, else the database."""
        key = _key(principal.acts_for)
        found = self._get(self._permissions, key, lambda: self._load_permissions(principal))
        return found if found is not None else Permissions()  # a loader never returns None

    def principal(self, principal_id: str) -> Principal | None:
        """The stored principal row, without permissions. None if it does not exist —
        never cached, so a principal created a moment later is found."""
        if self._load_principal is None:
            raise RuntimeError("this cache was built without a principal loader")
        loader = self._load_principal
        return self._get(self._principals, _key(principal_id), lambda: loader(principal_id))

    def holdings(self, holder_id: str) -> frozenset[str]:
        """The seats ``holder_id`` holds now. A cache built without a holdings
        loader holds no seats for anyone — today's behaviour, before the chart."""
        if self._load_holdings is None:
            return frozenset()
        loader = self._load_holdings
        found = self._get(self._holdings, _key(holder_id), lambda: loader(holder_id))
        return found if found is not None else frozenset()

    def _get(self, store: OrderedDict[str, V], key: str, load: Callable[[], V | None]) -> V | None:
        with self._lock:
            cached = store.get(key) if self._enabled else None
            if cached is not None:
                store.move_to_end(key)
                self.hits += 1
                return cached
            self.misses += 1
            generation = self._generation
        value = load()
        with self._lock:
            if value is not None and self._enabled and self._generation == generation:
                store[key] = value
                store.move_to_end(key)
                while len(store) > self._max_size:
                    store.popitem(last=False)
        return value

    def evict(self, payload: str) -> None:
        """Act on one invalidation message. Unknown payloads clear everything —
        a message this code does not understand must not leave stale entries."""
        with self._lock:
            self._generation += 1
            if payload.startswith(_PRINCIPAL_PREFIX):
                key = _key(payload[len(_PRINCIPAL_PREFIX):])
                self._permissions.pop(key, None)
                self._principals.pop(key, None)
                self._holdings.pop(key, None)
                return
            if payload != EVERYTHING:
                log.warning("unrecognised authz invalidation %r — clearing the cache", payload)
            self._clear()

    def _clear(self) -> None:
        self._permissions.clear()
        self._principals.clear()
        self._holdings.clear()

    def enable(self) -> None:
        """Invalidation is live: start caching, from empty. A no-op at size 0."""
        with self._lock:
            self._generation += 1
            self._clear()
            self._enabled = self._max_size > 0

    def disable(self) -> None:
        """Invalidation is not live: forget everything and bypass until re-enabled."""
        with self._lock:
            self._generation += 1
            self._clear()
            self._enabled = False
