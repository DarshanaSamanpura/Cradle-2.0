"""Anchors — typed edges from user-data instances to domain seed concepts.

DERIVED FROM AGENT.md §6 (Memory model) and §4 (Domain knowledge — seed).

# Why anchors exist

When the LLM remembers a user-data instance via ``memory_remember``
(a specific bank account, task, asset, family member — anything
concrete from the user's life), the resulting concept connects to the
brain only via cluster hubs at low weight (~0.2). Spreading activation
from a domain seed like ``"bank account"`` then walks outward through
the high-weight tool bridges (0.7-0.9) BEFORE reaching the user's
actual instances. So *"show me my accounts"* surfaces tool descriptions
instead of HER accounts.

The fix: an explicit typed edge from the instance to the matching
domain seed. The ``memory_anchor`` tool (``agent/memory_anchor.py``)
exposes ``hippo.link()`` to the LLM with a generic typed-edge schema;
the role prompt's anchor section (rendered from this list) tells the
LLM *which* anchors to apply per concept type.

This file declares the agent's anchor vocabulary. The role prompt's
``system_prompt()`` reads ``ANCHORS`` and, if non-empty, renders an
instruction table the LLM follows after every memory write.

# Authoring rules of thumb

- One row per (concept-shape → domain-seed) mapping. Same concept can
  legitimately anchor to multiple seeds (a school-fees expense is both
  a transaction AND a child-development concern); add a row for each.
- ``trigger`` is prose the LLM matches against — *"a specific bank
  account"* is the kind of thing it'll see and recognize.
- ``to`` MUST match a ``label`` in ``concepts.py`` exactly (case +
  whitespace). The engine auto-creates a stub on miss, which pollutes
  recall — a test should assert every ``to`` exists in the seed.
- ``edge_type``: prefer ``IS_A`` for instance-of-domain (an account IS_A
  bank account), ``PART_OF`` for membership (a family member PART_OF
  family management), ``RELATED_TO`` for loose association.
- ``weight``: 0.8 for clean instance-of, 0.7 for soft typing, 0.6 for
  loose association, 0.9 for tight identity (User Profile → _self).
- Skip preferences, nicknames, generic notes — no clean domain seed,
  forcing a wrong anchor pulls recall in the wrong direction forever.

Empty by default. Fill in once AGENT.md §4 (Domain knowledge) and §6
(Memory model) name the concept types your agent will write.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SeedAnchor:
    """A typed-edge mapping from a user-data instance shape to a domain seed."""

    trigger: str         # plain-language description the LLM matches against
    to: str              # target concept label — must exist in concepts.py
    edge_type: str = "IS_A"  # IS_A | PART_OF | RELATED_TO | BOUND_TO | ...
    weight: float = 0.8  # 0.0–1.0; default 0.8 for instance-of-domain


# ── Phase 1 anchors — fill from AGENT.md §6 + §4 ─────────────────────
ANCHORS: list[SeedAnchor] = [
    # Example (delete and replace with your domain):
    # SeedAnchor(
    #     trigger="a specific bank/cash/credit account the user owns",
    #     to="bank account", edge_type="IS_A", weight=0.8,
    # ),
    # SeedAnchor(
    #     trigger="a household task the user creates",
    #     to="household task", edge_type="IS_A", weight=0.8,
    # ),
    # SeedAnchor(
    #     trigger="a family member (spouse, parent, sibling)",
    #     to="family management", edge_type="PART_OF", weight=0.7,
    # ),
]


def all_anchors() -> list[SeedAnchor]:
    """Return the seed anchor list. Stable ordering (declaration order)."""
    return list(ANCHORS)
