"""Workflows — multi-step recipes across tools, when sequence matters.

DERIVED FROM AGENT.md §5 (Capabilities).

A workflow says: "to accomplish goal X, run tools A then B then C."
The LLM can use this as a hint when a request implies a multi-step
operation.

Authoring rules of thumb:
- Don't seed a workflow for a single-tool task — that's what bridges
  and intents are for.
- 3–7 steps max. Longer chains are usually a sign you're over-rigidly
  scripting what should be LLM judgment.
- Each ``step`` must reference a tool that's registered in tools.py.
  A test should fail if a workflow references an unknown tool.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SeedWorkflow:
    """A named sequence of tool invocations."""

    name: str
    description: str
    steps: tuple[str, ...]   # ordered tool names


# ── Phase 1 workflows — fill from AGENT.md §5 ────────────────────────
WORKFLOWS: list[SeedWorkflow] = [
    # Example (delete and replace with your domain):
    # SeedWorkflow(
    #     name="pay_and_reconcile",
    #     description="Pay a bill then log the outflow against a budget category.",
    #     steps=("finance_pay_bill", "finance_log_outflow"),
    # ),
]


def all_workflows() -> list[SeedWorkflow]:
    """Return the seed workflow list. Stable ordering (declaration order)."""
    return list(WORKFLOWS)
