"""Documents split by heading and declared per kind of seat (CRADLE-DECISIONS.md #103)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
import types
from collections.abc import Iterator
from pathlib import Path

import pytest

from agent.seats import documents

MANUAL = """# Estimates

How estimates work.

## Pricing a job

Use the labour list.

```
# not a heading
```

### Parts

Sell price from the stock list.

## Empty

## Pricing a job

Second one.
"""


@pytest.fixture
def root(tmp_path: Path) -> Iterator[Path]:
    before = documents._root
    documents.configure(tmp_path)
    yield tmp_path.resolve()
    documents._root = before


def _names(text: str) -> list[str]:
    return [s.section for s in documents.split(text, "docs/manual/estimates.md", "Estimates")]


def test_a_section_is_named_by_the_headings_above_it() -> None:
    assert _names(MANUAL) == ["Estimates", "Estimates › Pricing a job",
                              "Estimates › Pricing a job › Parts",
                              "Estimates › Pricing a job (2)"]
    [_, pricing, *_] = documents.split(MANUAL, "m.md", "M")
    assert pricing.body.startswith("Use the labour list.") and "# not a heading" in pricing.body


def test_without_a_title_the_file_names_the_document() -> None:
    assert _names("Intro.\n\n## Booking in\n\nAsk the plate.") == [
        "Estimates", "Estimates › Booking in"]


def test_only_a_changed_section_gets_a_new_fingerprint() -> None:
    before = documents.split(MANUAL, "m.md", "M")
    after = documents.split(MANUAL.replace("Second one.", "Second, changed."), "m.md", "M")
    assert [a.fingerprint == b.fingerprint for a, b in zip(before, after, strict=True)] == [
        True, True, True, False]


def test_startup_reads_every_declared_document(
    root: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    (root / "docs" / "manual").mkdir(parents=True)
    (root / "docs" / "manual" / "estimates.md").write_text(MANUAL, encoding="utf-8")
    monkeypatch.setattr(documents, "declared",
                        lambda: {"screen_assistant": ["docs/manual"]})
    [(key, found)] = documents.load().items()
    assert key == "screen_assistant" and {s.doc for s in found} == {"docs/manual/estimates.md"}


@pytest.mark.parametrize(("path", "said"), [("docs/missing", "does not exist"),
                                            ("../elsewhere.md", "outside KNOWLEDGE_ROOT"),
                                            ("empty", "holds no Markdown")])
def test_startup_refuses_a_document_it_cannot_read(
    root: Path, monkeypatch: pytest.MonkeyPatch, path: str, said: str,
) -> None:
    (root / "empty").mkdir()
    monkeypatch.setattr(documents, "declared", lambda: {"screen_assistant": [path]})
    with pytest.raises(documents.DocumentError, match=said):
        documents.load()


def test_the_project_declares_them_in_its_knowledge_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with monkeypatch.context() as absent:  # no agent/knowledge.py — whatever a project has
        absent.setattr(importlib.util, "find_spec", lambda name, package=None: None)
        assert documents.declared() == {}
    module = types.ModuleType("agent.knowledge")
    module.__spec__ = importlib.machinery.ModuleSpec("agent.knowledge", None)
    module.KNOWLEDGE = {"screen_assistant": ("docs/manual",)}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "agent.knowledge", module)
    assert documents.declared() == {"screen_assistant": ["docs/manual"]}
