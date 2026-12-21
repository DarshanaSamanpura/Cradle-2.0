"""A seat searches and reads the documents it knows, and only those
(CRADLE-DECISIONS.md #107). Real database with pgvector; the embedding model is
a fake that embeds by a few words."""

# ruff: noqa: F811 — the fixture imported below is a test argument

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.runtime import document_tools
from agent.runtime.document_tools import ReadDocument, Scope, SearchDocuments
from agent.runtime.embeddings import Embedder
from agent.seats import document_index, documents
from tests.routes.test_authz_routes import _sql
from tests.routes.test_screen_assistant import configured  # noqa: F401

Headers = dict[str, str]
NIGHT_AUDIT = "hotel:night_audit_reconciliation"
ESTIMATES = "# Estimates\n\nHow estimates work.\n\n## Pricing a job\n\nUse the labour list.\n"
PARTS = "# Parts\n\n## Ordering\n\nOrder from the stock list.\n"
WORDS = ("estimate", "order", "labour")


def _by_words(texts: list[str]) -> list[list[float]]:
    """A vector counting a few words — near in meaning means sharing them."""
    return [[float(t.lower().count(w)) for w in WORDS] + [0.1] for t in texts]


FAKE = Embedder("example/words", _by_words)


@pytest.fixture
def hotel(per_user_client: TestClient, admin: Headers, postgres_url: str, configured: None,
          tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, str]]:
    """A hotel company: its Screen Assistant knows the manual, its Night Audit agent
    the parts page; the index is built."""
    assert per_user_client.post("/api/org/templates/hotel/import", json={},
                                headers=admin).status_code == 201
    manual = tmp_path / "docs" / "manual"
    manual.mkdir(parents=True)
    (manual / "estimates.md").write_text(ESTIMATES, encoding="utf-8")
    (manual / "parts.md").write_text(PARTS, encoding="utf-8")
    monkeypatch.setattr(documents, "declared", lambda: {
        "screen_assistant": ["docs/manual"], NIGHT_AUDIT: ["docs/manual/parts.md"]})
    before = documents._root
    documents.configure(tmp_path)
    document_index.index_documents(FAKE)
    seats = {r["key"]: str(r["id"]) for r in _sql(
        postgres_url, "SELECT CASE WHEN seat_kind = 'screen_assistant' THEN 'assistant' "
                      "WHEN template_ref LIKE 'hotel@%%:night_audit_reconciliation' "
                      "THEN 'night_audit' ELSE 'other' END AS key, id FROM positions "
                      "WHERE seat_type = 'agent'")}
    yield seats
    documents._root = before


def test_each_seat_knows_only_its_declared_documents(hotel: dict[str, str]) -> None:
    assert document_index.known_by(hotel["assistant"]) == [
        "docs/manual/estimates.md", "docs/manual/parts.md"]
    assert document_index.known_by(hotel["night_audit"]) == ["docs/manual/parts.md"]
    assert document_index.known_by(hotel["other"]) == []


def test_a_search_returns_the_nearest_sections_with_their_text(hotel: dict[str, str]) -> None:
    scope = Scope(document_index.known_by(hotel["assistant"]), FAKE)
    found = document_tools.search(scope, "How do I price the labour on an estimate?")
    best = found["sections"][0]
    assert (best["section"], best["text"]) == ("Estimates › Pricing a job",
                                               "Use the labour list.")
    assert best["document"] == "docs/manual/estimates.md" and len(found["sections"]) == 3


def test_a_seat_never_finds_another_seats_documents(hotel: dict[str, str]) -> None:
    scope = Scope(document_index.known_by(hotel["night_audit"]), FAKE)
    found = document_tools.search(scope, "How do I price the labour on an estimate?")
    assert [s["section"] for s in found["sections"]] == ["Parts › Ordering"]
    assert "error" in document_tools.read(scope, "Estimates › Pricing a job")


def test_without_a_model_the_seat_gets_the_contents_and_reads_by_name(
    hotel: dict[str, str],
) -> None:
    scope = Scope(document_index.known_by(hotel["assistant"]), None)
    contents = document_tools.search(scope, "anything")
    assert contents["sections"] == ["Estimates", "Estimates › Pricing a job",
                                    "Parts › Ordering"] and contents["more"] == 0
    assert document_tools.read(scope, "Parts › Ordering") == {
        "section": "Parts › Ordering", "document": "docs/manual/parts.md",
        "text": "Order from the stock list."}


def test_a_failing_or_other_model_falls_back_to_the_contents(hotel: dict[str, str]) -> None:
    docs = document_index.known_by(hotel["assistant"])

    def down(texts: list[str]) -> list[list[float]]:
        raise ConnectionError("the provider is down")

    assert "sections" in document_tools.search(Scope(docs, Embedder("x/y", down)), "q")
    other = document_tools.search(Scope(docs, Embedder("example/other", _by_words)), "order")
    assert other["sections"][0] == "Estimates"  # nothing embedded by it yet: contents


def test_a_seat_with_documents_gets_both_tools_always_on(hotel: dict[str, str]) -> None:
    tools = asyncio.run(document_tools.for_seat(hotel["night_audit"], FAKE))
    assert [t.name for t in tools] == ["search_documents", "read_document"]
    assert all(t.always_on for t in tools)
    assert asyncio.run(document_tools.for_seat(hotel["other"], FAKE)) == []


def test_the_tools_answer_the_model(hotel: dict[str, str]) -> None:
    scope = Scope(document_index.known_by(hotel["assistant"]), FAKE)
    search, read = SearchDocuments(scope), ReadDocument(scope)
    assert asyncio.run(search.execute({"question": " "})) == {"error": "give the question"}
    assert asyncio.run(read.execute({})) == {"error": "give the section's name"}
    found = asyncio.run(search.execute({"question": "order stock"}))
    assert found["sections"][0]["section"] == "Parts › Ordering"
    assert asyncio.run(read.execute({"section": "Estimates"}))["text"] == "How estimates work."


def test_a_long_section_is_cut_in_a_search_and_whole_when_read(
    hotel: dict[str, str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(document_tools, "TEXT_MAX", 5)
    scope = Scope(document_index.known_by(hotel["night_audit"]), FAKE)
    [found] = document_tools.search(scope, "order")["sections"]
    assert found["text"] == "Order … (read_document for the rest)"
    assert document_tools.read(scope, "Parts › Ordering")["text"] == "Order from the stock list."


def test_a_broken_lookup_tells_the_model_it_failed(
    hotel: dict[str, str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(scope: Scope, question: str) -> Any:
        raise RuntimeError("database gone")

    monkeypatch.setattr(document_tools, "search", broken)
    tool = SearchDocuments(Scope([], FAKE))
    assert asyncio.run(tool.execute({"question": "q"})) == {
        "error": "the documents could not be read just now"}


def test_both_tools_say_what_is_read_is_looked_up_not_remembered() -> None:
    """CRADLE-DECISIONS.md #108: memory keeps a section's name, never a stale copy."""
    scope = Scope([], FAKE)
    for tool in (SearchDocuments(scope), ReadDocument(scope)):
        assert tool.description.endswith(document_tools.LOOKED_UP)
