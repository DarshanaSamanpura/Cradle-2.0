"""Tests for agent/authz/cache.py — pure, no database."""

from __future__ import annotations

import logging
import uuid

import pytest

from agent.authz import Permissions, Principal
from agent.authz.cache import PermissionCache

ALICE_ID = str(uuid.uuid4())
ALICE = Principal(id=ALICE_ID, kind="human")
BOB = Principal(id=str(uuid.uuid4()), kind="human")


class CountingLoader:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.answer = Permissions(capabilities=frozenset({"example_employee:read"}))

    def __call__(self, principal: Principal) -> Permissions:
        self.calls.append(principal.acts_for)
        return self.answer


def _cache(max_size: int = 10) -> tuple[PermissionCache, CountingLoader]:
    loader = CountingLoader()
    cache = PermissionCache(loader, max_size=max_size)
    cache.enable()
    return cache, loader


def test_a_second_lookup_does_not_query() -> None:
    cache, loader = _cache()
    first, second = cache.resolve(ALICE), cache.resolve(ALICE)
    assert first is second and len(loader.calls) == 1
    assert (cache.hits, cache.misses) == (1, 1)


def test_it_starts_disabled_and_bypasses_until_enabled() -> None:
    """Invalidation is not live until the listener says so."""
    loader = CountingLoader()
    cache = PermissionCache(loader)
    cache.resolve(ALICE)
    cache.resolve(ALICE)
    assert len(loader.calls) == 2 and len(cache) == 0 and not cache.enabled


def test_disabling_forgets_everything() -> None:
    cache, loader = _cache()
    cache.resolve(ALICE)
    cache.disable()
    cache.resolve(ALICE)
    assert len(loader.calls) == 2 and len(cache) == 0


def test_evicting_one_principal_leaves_the_others() -> None:
    cache, loader = _cache()
    cache.resolve(ALICE)
    cache.resolve(BOB)
    cache.evict(f"principal:{ALICE_ID}")
    cache.resolve(ALICE)
    cache.resolve(BOB)
    assert loader.calls == [ALICE_ID, BOB.id, ALICE_ID]


def test_evicting_everything() -> None:
    cache, _ = _cache()
    cache.resolve(ALICE)
    cache.resolve(BOB)
    cache.evict("*")
    assert len(cache) == 0


def test_an_unrecognised_message_clears_everything(caplog: pytest.LogCaptureFixture) -> None:
    """A message this code does not understand must not leave stale entries."""
    cache, _ = _cache()
    cache.resolve(ALICE)
    with caplog.at_level(logging.WARNING, logger="agent.authz"):
        cache.evict("group:something-new")
    assert len(cache) == 0 and "unrecognised" in caplog.text


def test_ids_are_compared_in_canonical_form() -> None:
    """A trigger prints a uuid lower-case; a token might not."""
    cache, _ = _cache()
    cache.resolve(Principal(id=ALICE_ID.upper(), kind="human"))
    cache.evict(f"principal:{ALICE_ID}")
    assert len(cache) == 0


def test_a_buddy_shares_its_owners_entry() -> None:
    cache, loader = _cache()
    cache.resolve(ALICE)
    cache.resolve(Principal(id=str(uuid.uuid4()), kind="agent", owner_id=ALICE_ID))
    assert loader.calls == [ALICE_ID]


def test_the_least_recently_used_entry_goes_first() -> None:
    cache, loader = _cache(max_size=2)
    carol = Principal(id=str(uuid.uuid4()), kind="human")
    cache.resolve(ALICE)
    cache.resolve(BOB)
    cache.resolve(ALICE)  # Alice is now the most recent
    cache.resolve(carol)  # evicts Bob
    cache.resolve(ALICE)
    cache.resolve(BOB)
    assert loader.calls == [ALICE_ID, BOB.id, carol.id, BOB.id]


def test_a_lookup_racing_an_invalidation_is_returned_but_not_kept() -> None:
    """The database was read before the change committed; keeping the result
    would cache the permissions the invalidation just revoked."""
    stale = Permissions(capabilities=frozenset({"example_employee:read"}))
    cache: PermissionCache

    def racing_loader(principal: Principal) -> Permissions:
        cache.evict(f"principal:{principal.acts_for}")  # lands mid-lookup
        return stale

    cache = PermissionCache(racing_loader)
    cache.enable()
    assert cache.resolve(ALICE) is stale
    assert len(cache) == 0


def test_a_lookup_racing_a_disable_is_not_kept() -> None:
    cache: PermissionCache

    def racing_loader(principal: Principal) -> Permissions:
        cache.disable()
        cache.enable()
        return Permissions()

    cache = PermissionCache(racing_loader)
    cache.enable()
    cache.resolve(ALICE)
    assert len(cache) == 0


def test_max_size_cannot_be_negative() -> None:
    with pytest.raises(ValueError, match="max_size"):
        PermissionCache(CountingLoader(), max_size=-1)


def test_size_zero_never_stores_even_when_enabled() -> None:
    """AUTHZ_CACHE_SIZE=0: every lookup reads the database."""
    loader = CountingLoader()
    cache = PermissionCache(loader, max_size=0)
    cache.enable()
    cache.resolve(ALICE)
    cache.resolve(ALICE)
    assert not cache.enabled and len(loader.calls) == 2


# ── Principal rows ──────────────────────────────────────────────────


def _rows_cache() -> tuple[PermissionCache, list[str]]:
    loads: list[str] = []

    def load(pid: str) -> Principal | None:
        loads.append(pid)
        return None if pid == "missing" else Principal(id=pid, kind="human", tenant_id="t1")

    cache = PermissionCache(CountingLoader(), load)
    cache.enable()
    return cache, loads


def test_a_principal_row_is_cached() -> None:
    cache, loads = _rows_cache()
    first, second = cache.principal(ALICE_ID), cache.principal(ALICE_ID)
    assert first is second and first is not None and first.tenant_id == "t1"
    assert loads == [ALICE_ID]


def test_a_missing_principal_is_never_cached() -> None:
    """Created a moment later, it must be found."""
    cache, loads = _rows_cache()
    assert cache.principal("missing") is None
    assert cache.principal("missing") is None
    assert loads == ["missing", "missing"]


def test_a_principal_message_evicts_the_row_and_the_permissions() -> None:
    cache, loads = _rows_cache()
    cache.principal(ALICE_ID)
    cache.resolve(ALICE)
    cache.evict(f"principal:{ALICE_ID}")
    assert len(cache) == 0


def test_rows_need_a_loader() -> None:
    with pytest.raises(RuntimeError, match="principal loader"):
        PermissionCache(CountingLoader()).principal(ALICE_ID)


# ── Holdings ────────────────────────────────────────────────────────


def _holdings_cache() -> tuple[PermissionCache, list[str]]:
    calls: list[str] = []

    def load(holder_id: str) -> frozenset[str]:
        calls.append(holder_id)
        return frozenset({"seat-a"})

    cache = PermissionCache(CountingLoader(), load_holdings=load, max_size=10)
    cache.enable()
    return cache, calls


def test_holdings_are_cached_and_forgotten_when_the_holder_changes() -> None:
    cache, calls = _holdings_cache()
    assert cache.holdings(ALICE_ID) == cache.holdings(ALICE_ID) == frozenset({"seat-a"})
    assert len(calls) == 1
    cache.evict(f"principal:{ALICE_ID}")
    cache.holdings(ALICE_ID)
    assert len(calls) == 2


def test_holdings_are_forgotten_on_a_full_invalidation() -> None:
    cache, calls = _holdings_cache()
    cache.holdings(ALICE_ID)
    cache.evict("*")
    cache.holdings(ALICE_ID)
    assert len(calls) == 2


def test_without_a_holdings_loader_nobody_holds_a_seat() -> None:
    cache, _ = _cache()
    assert cache.holdings(ALICE_ID) == frozenset()


def test_everyone_in_a_seat_shares_the_seats_permissions() -> None:
    cache, loader = _cache()
    seat = str(uuid.uuid4())
    cache.resolve(ALICE.in_seat(seat))
    cache.resolve(BOB.in_seat(seat))
    assert loader.calls == [seat]
