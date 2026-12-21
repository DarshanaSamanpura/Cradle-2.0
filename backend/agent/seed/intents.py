"""Intents — phrase patterns that route to a tool directly.

DERIVED FROM AGENT.md §4 (Domain knowledge — seed) and §5 (Capabilities).

An intent says: "if the user says something matching one of these
phrases, route straight to this tool — skip discovery." This is for
high-confidence shortcut paths. Less-confident routing belongs in
``bridges.py`` instead.

Authoring rules of thumb:
- 3–6 phrases per intent. Cover the natural variants without trying to
  hit every possible wording — the LLM handles paraphrase.
- Don't seed an intent for ambiguous tools. If "show me my schedule"
  could mean three different tools, leave it out and let discovery
  resolve via context.
- Phrases are example utterances, not regex. Exact matching is a code
  smell — the SDK uses semantic similarity over the phrase set.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SeedIntent:
    """User-utterance pattern → tool routing hint."""

    phrases: tuple[str, ...]  # example phrasings
    tool_name: str            # tool to route to
    description: str = ""


# ── Phase 1 intents — fill from AGENT.md §4/§5 ───────────────────────
INTENTS: list[SeedIntent] = [
    # Example (delete and replace with your domain):
    # SeedIntent(
    #     phrases=("pay my electricity", "settle the water bill", "I need to pay a bill"),
    #     tool_name="finance_pay_bill",
    #     description="Direct routing for outgoing-payment requests.",
    # ),
]


def all_intents() -> list[SeedIntent]:
    """Return the seed intent list. Stable ordering (declaration order)."""
    return list(INTENTS)
