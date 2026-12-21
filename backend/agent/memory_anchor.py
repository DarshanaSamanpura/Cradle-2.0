"""memory_anchor — connect user-data concepts to domain seed concepts.

DERIVED FROM AGENT.md §6 (Memory model). The anchor VOCABULARY (which
target each concept type maps to) lives in ``agent/seed/anchors.py``
and is rendered into the role prompt by ``role.system_prompt()``. This
file is the generic plumbing: a thin BaseTool that exposes
``hippo.link()`` to the LLM with a typed-edge schema.

# What this is

Tier-1 domain anchoring. After ``memory_remember`` stores an instance
concept (a specific account, task, asset, family member), the LLM
follows up with ``memory_anchor`` to wire that instance to the matching
domain seed via a typed edge — typically ``IS_A``. This is what lets
spreading activation from a seed like ``"bank account"`` actually reach
the user's account, instead of walking through high-weight tool
bridges and missing it.

# What stays generic vs domain-specific

- **Generic (this file):** the tool schema (from / to / edge_type /
  weight / description). No agent-specific logic — the same code works
  for a finance agent, an astrology agent, a data-science agent.
- **Domain (agent/seed/anchors.py + role prompt):** the vocabulary —
  which concept shape maps to which seed, with which edge type and
  weight. That's product knowledge; it lives in seed declarations.

# Architecture note

This is the "asserted" path of HippoDb's three-write architecture:

  • Asserted (this tool):    LLM declares typed edges, status=CONSOLIDATED.
  • Inferred (rule engine):  ingest emits PROVISIONAL edges from
                             statistical patterns (semantic similarity,
                             fact overlap, co-activation).
  • Structural (clusters):   HAS_PART/PART_OF edges to cluster hubs.

The three paths complement each other; they write different edges, not
duplicate ones. Conflict policy: ``HippoGraph.link()`` keeps the
existing edge type when the same pair is re-linked — the rule engine
"wins the race" if it fires first. See HippoDb's HippoGraphEdgeMutator
for type promotion.
"""

from __future__ import annotations

import logging

from agent.logging_config import log_req, log_res

# The reference agent runtime (agent/runtime/) registers this tool; import
# BaseTool from hippodb_agent. Until then we provide a minimal stub so the module
# imports cleanly under EchoHandler — keeps tests that only check the
# module structure runnable without the SDK installed.
try:  # pragma: no cover - SDK boundary
    from hippodb_agent import BaseTool  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - SDK not yet linked
    class BaseTool:  # type: ignore[no-redef]
        """Stub BaseTool for pre-SDK Cradle agents.

        Replaced by the real ``hippodb_agent.BaseTool`` once the SDK is
        installed via ``make install``. Keeps imports working under
        ``EchoHandler`` without forcing the SDK as a hard dependency.
        """
        name: str = ""
        description: str = ""
        input_schema: dict = {}
        hippo: object | None = None  # bound by registry at runtime

        async def execute(self, inp: dict) -> dict:  # noqa: D401
            raise NotImplementedError


log = logging.getLogger("hippodb.memory")


class MemoryAnchor(BaseTool):
    """Create a typed edge from a concept to a domain seed (anchor).

    Always-on for agents using HippoDb (declared via
    ``RoleConfig.always_on_tools=["memory_anchor"]`` in the SDK
    handler). The LLM calls this AFTER memory_remember to wire the
    just-stored concept to its domain seed — so memory_think from the
    seed can reach this concept on future queries.
    """

    name = "memory_anchor"
    description = (
        "Create a typed edge from a concept to a domain seed concept "
        "(anchor). Use AFTER memory_remember when storing instance "
        "concepts (a specific account, task, meal, family member, etc.) "
        "so memory_think can reach them from generic queries. The system "
        "prompt provides the anchor vocabulary for this domain — match "
        "target labels EXACTLY (case + whitespace). Default edge_type=IS_A, "
        "weight=0.8. Multiple anchors per concept are fine; call this tool "
        "once per anchor."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "from": {
                "type": "string",
                "description": (
                    "Concept label that was just remembered. Match the "
                    "label you used in memory_remember exactly."
                ),
            },
            "to": {
                "type": "string",
                "description": (
                    "Anchor target — a domain seed concept label. Must "
                    "match an existing concept label EXACTLY — a stub "
                    "gets auto-created on miss. Use the table in the "
                    "system prompt's Anchoring section."
                ),
            },
            "edge_type": {
                "type": "string",
                "description": (
                    "EdgeType. Common: IS_A (instance-of), PART_OF "
                    "(member-of), RELATED_TO (loose), BOUND_TO (strong "
                    "functional). Default IS_A."
                ),
            },
            "weight": {
                "type": "number",
                "description": (
                    "0.0–1.0 (default 0.8). Use 0.8 for clean instance-of, "
                    "0.7 for soft typing, 0.6 for loose association, 0.9 "
                    "for tight identity."
                ),
            },
            "description": {
                "type": "string",
                "description": (
                    "Optional. Defaults to '<from> <edge_type> <to>'."
                ),
            },
        },
        "required": ["from", "to"],
    }

    async def execute(self, inp: dict) -> dict:
        from_label = (inp.get("from") or "").strip()
        to_label = (inp.get("to") or "").strip()
        if not from_label or not to_label:
            return {
                "error": "Both 'from' and 'to' are required.",
                "got": {"from": from_label, "to": to_label},
            }

        edge_type = (inp.get("edge_type") or "IS_A").strip().upper()
        weight = inp.get("weight")
        if weight is None:
            weight = 0.8
        else:
            try:
                weight = float(weight)
            except (TypeError, ValueError):
                return {"error": f"weight must be numeric, got {weight!r}"}
        description = (inp.get("description") or
                       f"{from_label} {edge_type} {to_label}")

        # Anchor failures are NON-FATAL. The concept the LLM just stored
        # via memory_remember is already in the brain — failing the
        # anchor must not look like the whole memory write failed.
        fabric = getattr(self.hippo, "fabric", "unknown")
        try:
            log_req(log, "LINK", fabric,
                    from_label=from_label, to_label=to_label,
                    edge_type=edge_type, weight=weight)
            result = await self.hippo.link(  # type: ignore[union-attr]
                from_label, to_label,
                weight=weight,
                description=description,
                edge_type=edge_type,
            )
            log_res(log, "LINK", fabric,
                    edge_status=result.get("edgeStatus") or "CONSOLIDATED",
                    weight=result.get("weight", weight))
        except Exception as e:
            log.exception(
                "ANCHOR FAILED: %s --[%s,w=%.2f]--> %s",
                from_label, edge_type, weight, to_label,
            )
            return {
                "anchored": False,
                "error": f"Link request failed: {e}",
                "from": from_label,
                "to": to_label,
                "edge_type": edge_type,
            }

        log.info(
            "ANCHOR: %s --[%s,w=%.2f]--> %s",
            from_label, edge_type, weight, to_label,
        )
        return {
            "anchored": True,
            "from": from_label,
            "to": to_label,
            "edge_type": result.get("edgeType") or edge_type,
            "edge_status": result.get("edgeStatus") or "CONSOLIDATED",
            "weight": result.get("weight", weight),
        }


def get_memory_anchor_tools() -> list:
    """Tools to register alongside agent's other custom tools when the
    SDK handler is wired — the reference runtime does (agent/runtime/tools.py).

    Returns ``[MemoryAnchor()]``. The SDK's tool registry binds
    ``self.hippo`` at registration time.
    """
    return [MemoryAnchor()]
