"""Contract tests for SeedAnchor — the typed-edge mapping primitive.

Mirrors the shape guarantees pinned by test_seed_primitives.py for
bridges/intents/rules/workflows. The default ANCHORS list must be
empty so day-zero EchoHandler agents don't pay any prompt cost; the
dataclass must be frozen so prompt rendering stays deterministic.

The "anchor target exists in concepts.py" check is intentionally NOT
here — it would block the empty default. Add it as a domain-specific
test in your agent once ANCHORS is populated.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from agent.seed import anchors as anchors_mod
from agent.seed.anchors import ANCHORS, SeedAnchor, all_anchors


def test_seed_anchor_is_frozen() -> None:
    a = SeedAnchor(trigger="x", to="y")
    with pytest.raises(FrozenInstanceError):
        a.weight = 0.9  # type: ignore[misc]


def test_seed_anchor_defaults() -> None:
    """IS_A at 0.8 is the most common case — instance-of-domain. Defaults
    should match so devs typing the example don't need to specify them."""
    a = SeedAnchor(trigger="any concept", to="some_seed")
    assert a.edge_type == "IS_A"
    assert a.weight == 0.8


def test_seed_anchor_accepts_explicit_fields() -> None:
    a = SeedAnchor(
        trigger="a family member",
        to="family management",
        edge_type="PART_OF",
        weight=0.7,
    )
    assert a.edge_type == "PART_OF"
    assert a.weight == 0.7


def test_all_anchors_returns_copy() -> None:
    """Mutating the snapshot must not mutate the registry — same property
    bridges/intents/rules/workflows already pin."""
    snap = all_anchors()
    assert isinstance(snap, list)
    snap.append(SeedAnchor(trigger="injected", to="x"))
    assert len(all_anchors()) == len(ANCHORS)


def test_anchors_module_is_a_list_of_anchors() -> None:
    """Empty in Cradle Core — fresh agents pay no prompt cost until they declare
    anchors — and a project's own in a project, so never assert it empty. The
    no-anchors prompt is tested in test_role.py with ANCHORS set explicitly."""
    assert isinstance(anchors_mod.ANCHORS, list)
    assert all(isinstance(a, SeedAnchor) for a in anchors_mod.ANCHORS)
