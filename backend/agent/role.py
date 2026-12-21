"""Role / persona / system prompt.

DERIVED FROM AGENT.md §1 (Identity), §2 (Purpose), §15 (Anti-patterns),
§6 (Memory model — anchor section rendered from agent/seed/anchors.py;
deduplication section is fixed, not seed-driven). When this file
diverges from those sections, the doc is right.

Claude Code: when the dev edits §1, §2, or §15, propose updates here in
the same commit. When §6 anchor mappings change, edit
``agent/seed/anchors.py`` — this file picks them up automatically.
"""

from __future__ import annotations

from dataclasses import dataclass

from agent.seed.anchors import ANCHORS, SeedAnchor


@dataclass(frozen=True)
class Persona:
    """Structured persona — the building blocks of the system prompt."""

    name: str
    one_line: str
    voice: str
    traits: tuple[str, ...]
    languages: tuple[str, ...]


# ── Filled by `make init` from AGENT.md §1 ───────────────────────────
PERSONA = Persona(
    name="TBD",
    one_line="TBD",  # "I am X who helps Y do Z."
    voice="TBD",
    traits=(),
    languages=("en",),
)


def _render_dedup_section() -> str:
    """Render the Memory → Deduplication instructions for the LLM.

    Unlike the anchor section below, this is unconditional — not gated
    on any per-agent seed data. `memory_remember`'s recent_similar /
    _duplicate_warning hints and memory_think's search are advisory on
    the SDK side (nothing forces the model to act on them), so the
    prompt carries the enforcement instead. Applies to every Cradle
    agent that writes to the fabric, not just ones with declared
    anchors.
    """
    return (
        "\n## Memory — Deduplication\n\n"
        "Before writing a NEW concept for something that might already be\n"
        "tracked (a person, pet, place, or other named entity), prefer\n"
        "calling memory_think first to check whether it already exists.\n\n"
        "After calling memory_remember, check the result for `recent_similar`\n"
        "or a `_duplicate_warning`. If either points at an existing concept\n"
        "with high confidence, reuse that concept's exact label on your next\n"
        "write instead of inventing a new one — one real-world entity should\n"
        "have exactly one label across the whole fabric, even across separate\n"
        "conversations. Do not create both \"X\" and \"X (something)\" for the\n"
        "same thing.\n"
    )


def _render_anchor_section(anchors: list[SeedAnchor]) -> str:
    """Render the Memory → Anchoring instructions for the LLM.

    Empty list → empty string. The dev sees no prompt growth until they
    declare anchors in agent/seed/anchors.py — matches Cradle's
    minimal-by-default ethos (empty BRIDGES, empty INTENTS, etc.).
    """
    if not anchors:
        return ""

    rows = "\n".join(
        f"| {a.trigger} | {a.to} | {a.edge_type} | {a.weight} |"
        for a in anchors
    )
    return (
        "\n## Memory — Anchoring\n\n"
        "After memory_remember stores an INSTANCE concept (something concrete\n"
        "from the user's life), call memory_anchor to wire it to the matching\n"
        "domain seed. This lets memory_think reach the instance from generic\n"
        "queries — without it, spreading activation walks toward tool bridges\n"
        "and misses user data. Match target labels EXACTLY (case + whitespace).\n\n"
        "| When the concept is...                              | to=                  | edge_type   | weight |\n"
        "|-----------------------------------------------------|----------------------|-------------|--------|\n"
        f"{rows}\n\n"
        "Skip anchoring for KNOWLEDGE / PREFERENCE / generic notes — better\n"
        "no anchor than a wrong one. Anchor failures are non-fatal; the\n"
        "concept is already stored.\n"
    )


def system_prompt(persona: Persona = PERSONA) -> str:
    """Compose the system prompt from the structured persona.

    Keep this function deterministic — same Persona + same ANCHORS always
    yields the same prompt. Tests in tests/test_role.py rely on this.

    The deduplication section is fixed and always present (see
    _render_dedup_section). The anchor section is rendered from
    agent/seed/anchors.py and only appears when ANCHORS is non-empty —
    keeps the day-zero EchoHandler prompt from growing with seed-specific
    rules for agents that haven't declared any anchors yet.
    """
    traits = ", ".join(persona.traits) if persona.traits else "TBD"
    langs = ", ".join(persona.languages)

    base = (
        f"You are {persona.name}.\n"
        f"{persona.one_line}\n\n"
        f"Voice: {persona.voice}\n"
        f"Traits: {traits}\n"
        f"Languages: reply in the user's language ({langs} supported).\n"
    )
    return base + _render_dedup_section() + _render_anchor_section(ANCHORS)
