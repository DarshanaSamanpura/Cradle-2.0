"""Seed concept contract tests."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

from agent.seed.concepts import CONCEPTS, SeedConcept, all_concepts


def test_seed_concept_is_frozen() -> None:
    c = SeedConcept(label="x", type="DOMAIN")
    import pytest

    with pytest.raises(FrozenInstanceError):
        c.label = "y"  # type: ignore[misc]


def test_all_concepts_returns_copy() -> None:
    snap = all_concepts()
    assert isinstance(snap, list)
    # Mutating the snapshot must not mutate the registry
    snap.append(SeedConcept(label="injected", type="DOMAIN"))
    assert len(all_concepts()) == len(CONCEPTS)


def test_concept_default_tags_and_description() -> None:
    c = SeedConcept(label="bill payment", type="DOMAIN")
    assert c.tags == ()
    assert c.description == ""
    # aliases default to empty — non-multilingual concepts pay no schema cost
    assert c.aliases == ()


def test_concept_accepts_aliases() -> None:
    # Identity-dedup will merge cross-locale duplicates via these.
    c = SeedConcept(
        label="bill payment",
        type="DOMAIN",
        aliases=("paiement de facture", "factuur betalen"),
    )
    assert c.aliases == ("paiement de facture", "factuur betalen")
