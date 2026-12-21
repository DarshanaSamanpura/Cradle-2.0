"""Contract tests for the four secondary seed primitives.

``test_seed.py`` covers concepts. This file covers bridges, intents,
rules, and workflows so every primitive has the same shape guarantees.

These tests are also the pattern a domain-specific agent should copy
when writing its own seed-completeness tests (orphan checks, type
coverage, citations present, etc.).
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from agent.seed import bridges as bridges_mod
from agent.seed import intents as intents_mod
from agent.seed import rules as rules_mod
from agent.seed import workflows as workflows_mod
from agent.seed.bridges import BRIDGES, SeedBridge, all_bridges
from agent.seed.intents import INTENTS, SeedIntent, all_intents
from agent.seed.rules import RULES, SeedRule, all_rules
from agent.seed.workflows import WORKFLOWS, SeedWorkflow, all_workflows

# ── SeedBridge ──────────────────────────────────────────────────────


def test_seed_bridge_is_frozen() -> None:
    b = SeedBridge(concept_label="x", tool_name="y")
    with pytest.raises(FrozenInstanceError):
        b.weight = 0.9  # type: ignore[misc]


def test_seed_bridge_default_weight_and_description() -> None:
    b = SeedBridge(concept_label="bill payment", tool_name="finance_pay_bill")
    assert b.weight == 0.7
    assert b.description == ""
    # edge_type defaults to None — the SDK adapter must translate that to
    # the engine's legacy RELATED_TO so old bridges keep working.
    assert b.edge_type is None


def test_seed_bridge_accepts_edge_type() -> None:
    b = SeedBridge(
        concept_label="step_1", tool_name="step_2",
        edge_type="PRECEDES",
        description="workflow ordering",
    )
    assert b.edge_type == "PRECEDES"


def test_all_bridges_returns_copy() -> None:
    snap = all_bridges()
    assert isinstance(snap, list)
    snap.append(SeedBridge(concept_label="x", tool_name="y"))
    assert len(all_bridges()) == len(BRIDGES)


def test_bridges_module_is_a_list_of_bridges() -> None:
    # Empty in Cradle Core; a project's seed in a project (never assert it empty).
    assert isinstance(bridges_mod.BRIDGES, list)
    assert all(isinstance(b, SeedBridge) for b in bridges_mod.BRIDGES)


# ── SeedIntent ──────────────────────────────────────────────────────


def test_seed_intent_is_frozen() -> None:
    i = SeedIntent(phrases=("hi",), tool_name="t")
    with pytest.raises(FrozenInstanceError):
        i.tool_name = "other"  # type: ignore[misc]


def test_seed_intent_phrases_is_tuple() -> None:
    i = SeedIntent(phrases=("a", "b", "c"), tool_name="t")
    assert isinstance(i.phrases, tuple)
    assert len(i.phrases) == 3


def test_all_intents_returns_copy() -> None:
    snap = all_intents()
    snap.append(SeedIntent(phrases=("z",), tool_name="t"))
    assert len(all_intents()) == len(INTENTS)


def test_intents_module_is_a_list_of_intents() -> None:
    assert isinstance(intents_mod.INTENTS, list)
    assert all(isinstance(i, SeedIntent) for i in intents_mod.INTENTS)


# ── SeedRule ────────────────────────────────────────────────────────


def test_seed_rule_requires_provenance() -> None:
    # source is mandatory (no default) — provenance is what saves you
    # six months later.
    with pytest.raises(TypeError):
        SeedRule(  # type: ignore[call-arg]
            label="x", type="HARD_GATE", description="d", confidence=1.0
        )


def test_seed_rule_round_trip() -> None:
    r = SeedRule(
        label="no_blame",
        type="HARD_GATE",
        description="Never use blame language.",
        source="AGENT.md §10 — locked 2026-05-05",
        confidence=1.0,
    )
    assert r.label == "no_blame"
    assert r.confidence == 1.0
    with pytest.raises(FrozenInstanceError):
        r.confidence = 0.5  # type: ignore[misc]


def test_all_rules_returns_copy() -> None:
    snap = all_rules()
    snap.append(
        SeedRule(label="x", type="GUIDELINE", description="d", source="s", confidence=0.5)
    )
    assert len(all_rules()) == len(RULES)


def test_rules_module_is_a_list_of_rules() -> None:
    assert isinstance(rules_mod.RULES, list)
    assert all(isinstance(r, SeedRule) for r in rules_mod.RULES)


# ── SeedWorkflow ────────────────────────────────────────────────────


def test_seed_workflow_steps_is_tuple() -> None:
    w = SeedWorkflow(name="pay_and_reconcile", description="d", steps=("a", "b"))
    assert isinstance(w.steps, tuple)


def test_seed_workflow_is_frozen() -> None:
    w = SeedWorkflow(name="x", description="d", steps=("a",))
    with pytest.raises(FrozenInstanceError):
        w.name = "y"  # type: ignore[misc]


def test_all_workflows_returns_copy() -> None:
    snap = all_workflows()
    snap.append(SeedWorkflow(name="x", description="d", steps=("a",)))
    assert len(all_workflows()) == len(WORKFLOWS)


def test_workflows_module_is_a_list_of_workflows() -> None:
    assert isinstance(workflows_mod.WORKFLOWS, list)
    assert all(isinstance(w, SeedWorkflow) for w in workflows_mod.WORKFLOWS)
