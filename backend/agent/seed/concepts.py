"""Domain concepts — seed nodes for the HippoDb fabric.

DERIVED FROM AGENT.md §4. Add concepts that represent the agent's domain
knowledge. Each concept has a label, a type, and tags.

Claude Code: don't fabricate concepts. If §4 is 🔴, ask the dev about the
domain before adding entries here.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SeedConcept:
    label: str
    type: str  # e.g. "DOMAIN", "ENTITY", "ACTION" — define your own taxonomy in §4
    tags: tuple[str, ...] = ()
    description: str = ""
    # Alternative names for the same concept — translations, abbreviations,
    # nicknames. Populated into HippoDb's first-class ConceptNode.aliases
    # field at ingest. Identity-dedup uses these to merge cross-language /
    # cross-locale duplicates the agent might otherwise write under
    # different titles. Leave empty for monolingual single-name concepts.
    aliases: tuple[str, ...] = ()


# ── Phase 1 concept set — fill from AGENT.md §4 ──────────────────────
CONCEPTS: list[SeedConcept] = [
    # Example (delete and replace with your domain):
    # SeedConcept(label="bill payment", type="DOMAIN", tags=("finance", "outflow"),
    #             description="Recurring or one-off outgoing payments."),
]


def all_concepts() -> list[SeedConcept]:
    """Return the seed concept list. Stable ordering (declaration order)."""
    return list(CONCEPTS)
