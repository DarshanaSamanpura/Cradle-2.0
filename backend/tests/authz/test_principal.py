"""Tests for agent/authz/principal.py."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from agent.authz import Principal

# ── Construction ────────────────────────────────────────────────────


def test_human_principal() -> None:
    p = Principal(id="u1", kind="human")
    assert not p.is_agent
    assert p.owner_id is None
    assert p.tenant_id is None


def test_agent_principal_carries_its_owner() -> None:
    p = Principal(id="a1", kind="agent", owner_id="u1")
    assert p.is_agent
    assert p.owner_id == "u1"


def test_tenant_is_optional_but_present() -> None:
    """Nullable so single-tenant projects ignore it, but on the type from the
    first commit — retrofitting tenancy means revisiting every decision written
    without it."""
    assert Principal(id="u1", kind="human").tenant_id is None
    assert Principal(id="u1", kind="human", tenant_id="acme").tenant_id == "acme"


# ── acts_for — the Buddy rule ───────────────────────────────────────


def test_buddy_acts_for_its_owner() -> None:
    """A Buddy's entitlements are its owner's, so resolution starts from the
    owner. Per call, never snapshotted, so revocation needs nothing invalidated."""
    assert Principal(id="a1", kind="agent", owner_id="u1").acts_for == "u1"


def test_human_acts_for_itself() -> None:
    assert Principal(id="u1", kind="human").acts_for == "u1"


def test_ownerless_agent_acts_for_itself() -> None:
    """A future background or system agent has no owner to inherit from. Out of
    scope for this phase; the type already admits it."""
    assert Principal(id="a1", kind="agent").acts_for == "a1"


# ── Invariants ──────────────────────────────────────────────────────


def test_human_cannot_have_an_owner() -> None:
    """A human owning another principal is the Buddy relationship pointing the
    wrong way, and would make entitlement resolution walk to someone else's
    permissions rather than fail."""
    with pytest.raises(ValueError, match="cannot have an owner_id"):
        Principal(id="u1", kind="human", owner_id="u2")


def test_principal_cannot_own_itself() -> None:
    with pytest.raises(ValueError, match="cannot own itself"):
        Principal(id="a1", kind="agent", owner_id="a1")


def test_id_is_required() -> None:
    with pytest.raises(ValueError, match="id is required"):
        Principal(id="", kind="human")


def test_kind_is_constrained() -> None:
    with pytest.raises(ValueError, match="must be 'human' or 'agent'"):
        Principal(id="x1", kind="service")  # type: ignore[arg-type]


def test_principal_is_frozen() -> None:
    """Decided once at the adapter boundary. A service function that could
    rewrite its own caller is not an enforcement point."""
    p = Principal(id="u1", kind="human")
    with pytest.raises(FrozenInstanceError):
        p.id = "u2"  # type: ignore[misc]


# ── Seats ───────────────────────────────────────────────────────────


def test_a_caller_in_a_seat_acts_for_the_seat() -> None:
    p = Principal(id="u1", kind="human", seat_id="s1")
    assert p.acts_for == "s1"


def test_in_seat_switches_the_seat_and_drops_permissions() -> None:
    from agent.authz import Permissions

    p = Principal(id="u1", kind="human", seat_id="s1").with_permissions(
        Permissions(capabilities=frozenset({"x:y"})))
    moved = p.in_seat("s2")
    assert (moved.seat_id, moved.acts_for, moved.permissions) == ("s2", "s2", None)
    assert p.in_seat(None).acts_for == "u1"


def test_with_permissions_keeps_the_seat() -> None:
    from agent.authz import Permissions

    p = Principal(id="u1", kind="human", seat_id="s1").with_permissions(Permissions())
    assert p.seat_id == "s1"


def test_a_principal_cannot_be_its_own_seat() -> None:
    with pytest.raises(ValueError, match="its own seat"):
        Principal(id="u1", kind="human", seat_id="u1")


def test_a_position_is_never_a_caller() -> None:
    with pytest.raises(ValueError, match="kind"):
        Principal(id="p1", kind="position")  # type: ignore[arg-type]
