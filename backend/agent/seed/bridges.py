"""Bridges — weighted concept→tool edges.

DERIVED FROM AGENT.md §4 (Domain knowledge — seed) and §5 (Capabilities).

A bridge tells the agent: "when the user's message touches concept X,
tool Y is a good route." Discovery uses these to surface tools without
asking the LLM to enumerate them.

Authoring rules of thumb:
- Start a new bridge at weight 0.7. Promote to 0.85+ once you've seen
  it perform reliably in chat. Demote (or remove) bridges that misfire.
- Don't bridge a concept to a tool that doesn't exist yet. Add the tool
  first (AGENT.md §5 + agent/tools.py), then bridge.
- A concept can bridge to multiple tools — the agent uses the weights
  to rank.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SeedBridge:
    """Weighted edge from a concept label to a tool name."""

    concept_label: str   # must match a label in concepts.py
    tool_name: str       # must match a tool registered in tools.py
    weight: float = 0.7  # 0.0–1.0; default 0.7 for new edges
    description: str = ""
    # Optional EdgeType for HippoDb's typed-edge surface. Leave None to
    # default to RELATED_TO (the legacy generic associative edge — same
    # behavior as before typed edges existed). Useful values:
    #   "PRECEDES"   — workflow step → next step
    #   "BRIDGES_TO" — concept routes to a tool (if you've added it)
    #   "GOVERNS"    — rule applies to a tool
    #   "IS_A"       — taxonomic
    # See com.hippodb.core.EdgeType for the full vocabulary.
    edge_type: str | None = None


# ── Phase 1 bridges — fill from AGENT.md §4/§5 ───────────────────────
BRIDGES: list[SeedBridge] = [
    # Example (delete and replace with your domain):
    # SeedBridge(concept_label="bill payment", tool_name="finance_pay_bill",
    #            weight=0.85, description="Direct intent → tool routing."),
]


def all_bridges() -> list[SeedBridge]:
    """Return the seed bridge list. Stable ordering (declaration order)."""
    return list(BRIDGES)
