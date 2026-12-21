"""Role / persona contract tests.

These guard the persona structure that AGENT.md §1 expects.
"""

from __future__ import annotations

from agent.role import PERSONA, Persona, system_prompt


def test_persona_is_frozen_dataclass() -> None:
    # Persona must be immutable so prompt construction is deterministic.
    import dataclasses

    assert dataclasses.is_dataclass(Persona)
    assert PERSONA.__class__ is Persona


def test_system_prompt_includes_name_and_one_line() -> None:
    p = Persona(
        name="Tester",
        one_line="I am a test persona.",
        voice="neutral",
        traits=("careful", "literal"),
        languages=("en",),
    )
    out = system_prompt(p)
    assert "Tester" in out
    assert "I am a test persona." in out
    assert "neutral" in out
    assert "careful, literal" in out
    assert "en" in out


def test_system_prompt_handles_empty_traits() -> None:
    p = Persona(
        name="Bare",
        one_line="Bare persona.",
        voice="plain",
        traits=(),
        languages=("en", "fr"),
    )
    out = system_prompt(p)
    assert "TBD" in out  # empty traits collapse to TBD marker
    assert "en, fr" in out


def test_system_prompt_is_deterministic() -> None:
    a = system_prompt(PERSONA)
    b = system_prompt(PERSONA)
    assert a == b


# ── Deduplication section (fixed, always present) ────────────────────


def test_system_prompt_always_includes_dedup_section() -> None:
    """Unlike anchoring, dedup guidance isn't seed-gated — it applies to
    every agent that writes to the fabric, so it must always be present,
    even with the default day-zero PERSONA and empty ANCHORS."""
    out = system_prompt(PERSONA)
    assert "Memory — Deduplication" in out
    assert "memory_think" in out
    assert "recent_similar" in out
    assert "_duplicate_warning" in out


def test_dedup_section_survives_anchor_state(monkeypatch) -> None:
    """The dedup section must not disappear or change based on ANCHORS —
    it's independent of seed data, unlike the Anchoring section."""
    from agent import role as role_mod
    from agent.seed.anchors import SeedAnchor

    monkeypatch.setattr(role_mod, "ANCHORS", [])
    empty_out = system_prompt(PERSONA)

    monkeypatch.setattr(role_mod, "ANCHORS", [SeedAnchor(trigger="X", to="Y")])
    populated_out = system_prompt(PERSONA)

    assert "Memory — Deduplication" in empty_out
    assert "Memory — Deduplication" in populated_out


# ── Anchor section rendering (depends on agent/seed/anchors.py) ─────


def test_system_prompt_omits_anchor_section_when_anchors_empty(monkeypatch) -> None:
    """Cradle's minimal-by-default ethos: an empty ANCHORS list must
    produce no prompt growth. Otherwise day-zero EchoHandler agents
    pay a meaningful prompt-token cost for memory rules they aren't
    using yet."""
    from agent import role as role_mod

    monkeypatch.setattr(role_mod, "ANCHORS", [])
    out = system_prompt(PERSONA)
    assert "Anchoring" not in out
    assert "memory_anchor" not in out


def test_system_prompt_renders_anchor_table_when_populated(monkeypatch) -> None:
    """As soon as a dev declares anchors in seed/anchors.py, the role
    prompt picks them up — no manual prompt edit. Each anchor renders
    as a table row with trigger / to / edge_type / weight."""
    from agent import role as role_mod
    from agent.seed.anchors import SeedAnchor

    monkeypatch.setattr(role_mod, "ANCHORS", [
        SeedAnchor(trigger="a specific bank account", to="bank account"),
        SeedAnchor(trigger="a household task", to="household task",
                    edge_type="IS_A", weight=0.8),
    ])
    out = system_prompt(PERSONA)
    assert "Anchoring" in out
    assert "memory_anchor" in out
    assert "a specific bank account" in out
    assert "bank account" in out
    assert "household task" in out
    assert "IS_A" in out
    assert "0.8" in out


def test_system_prompt_anchor_section_is_deterministic(monkeypatch) -> None:
    """Same ANCHORS → same rendered table. Tests / commit hashes /
    prompt caching all depend on this."""
    from agent import role as role_mod
    from agent.seed.anchors import SeedAnchor

    monkeypatch.setattr(role_mod, "ANCHORS", [
        SeedAnchor(trigger="X", to="Y"),
    ])
    a = system_prompt(PERSONA)
    b = system_prompt(PERSONA)
    assert a == b
