"""Rules — typed conditionals with confidence weights and source citations.

DERIVED FROM AGENT.md §10 (Compliance & safety) and §4 (Domain knowledge).

Rules encode things the agent must check or apply at runtime: hard
gates ("never use blame language"), domain principles ("revenue is
recognized when earned"), or learned guidelines.

Every rule MUST carry a ``source`` — provenance is what saves you
when six months later someone asks "why is this rule here?". Without
it, the seed becomes folklore.

Confidence scale:
- 1.0  hard gate / explicit user lock / unambiguous canon
- 0.9  multi-source classical / well-established
- 0.7  single classical or canonical source
- 0.5  contested across canonical sources
- 0.3  modern synthesis / domain folklore

Authoring rules of thumb:
- Hard gates (1.0) belong in code paths AND in this list. The list
  documents intent; the code enforces.
- Don't seed rules the LLM already follows reliably. If GPT-class
  models won't say "you failed" without prompting, you don't need a
  no-blame rule. (You probably do, but check.)
- Type names are project-specific. Common: HARD_GATE, GUIDELINE,
  PRINCIPLE, SAFETY, DOMAIN_RULE.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SeedRule:
    """A conditional with provenance and confidence."""

    label: str            # short identifier
    type: str             # HARD_GATE | GUIDELINE | DOMAIN_RULE | ...
    description: str      # what the rule says (prose)
    source: str           # provenance — required, no default
    confidence: float     # 0.0–1.0


# ── Phase 1 rules — fill from AGENT.md §10 + §4 ──────────────────────
RULES: list[SeedRule] = [
    # Example (delete and replace with your domain's gates and principles):
    # SeedRule(
    #     label="no_blame_language",
    #     type="HARD_GATE",
    #     description="Never use words like 'failed', 'missed', 'wasted' "
    #                 "when reflecting on the user's day.",
    #     source="AGENT.md §10 — locked 2026-05-05 (Decision #1)",
    #     confidence=1.0,
    # ),
]


def all_rules() -> list[SeedRule]:
    """Return the seed rule list. Stable ordering (declaration order)."""
    return list(RULES)
