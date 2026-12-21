"""The documents seats know, kept in ``document_sections`` and embedded by the
``document_index`` job (CRADLE-DECISIONS.md #107). Real database with pgvector;
the embedding model is a recording fake."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from agent import db, transactions
from agent.runtime.embeddings import Embedder, as_vector, build_embedder
from agent.seats import document_index, documents
from agent.settings import Settings

ESTIMATES = "# Estimates\n\nHow estimates work.\n\n## Pricing a job\n\nUse the labour list.\n"
PARTS = "# Parts\n\n## Ordering\n\nOrder from the stock list.\n"


class _Model:
    """Embeds each text as (its length, 1, 0); records what it was asked."""

    def __init__(self, name: str = "example/embed", failing: bool = False) -> None:
        self.asked: list[str] = []
        self.failing = failing
        self.embedder = Embedder(name, self.embed)

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self.failing:
            raise ConnectionError("the provider is down")
        self.asked += texts
        return [[float(len(t)), 1.0, 0.0] for t in texts]


@pytest.fixture
def pool(db_conn: db.DbConn, postgres_url: str) -> Iterator[db.DbPool]:
    p = db.create_pool(postgres_url)
    transactions.install_pool(p)
    try:
        yield p
    finally:
        transactions.install_pool(None)
        p.close()


@pytest.fixture
def manual(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    folder = tmp_path / "docs" / "manual"
    folder.mkdir(parents=True)
    (folder / "estimates.md").write_text(ESTIMATES, encoding="utf-8")
    (folder / "parts.md").write_text(PARTS, encoding="utf-8")
    monkeypatch.setattr(documents, "declared", lambda: {
        "screen_assistant": ["docs/manual"], "example:clerk": ["docs/manual/parts.md"]})
    before = documents._root
    documents.configure(tmp_path)
    yield folder
    documents._root = before


def _rows(conn: db.DbConn) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute("SELECT section, position, model, embedding::text AS embedding "
                    "FROM document_sections ORDER BY doc, position")
        return list(cur.fetchall())


def test_each_section_is_indexed_once_and_embedded_with_its_name(
    pool: db.DbPool, db_conn: db.DbConn, manual: Path,
) -> None:
    model = _Model()
    assert document_index.index_documents(model.embedder) == 3
    rows = _rows(db_conn)
    assert [(r["section"], r["position"]) for r in rows] == [
        ("Estimates", 0), ("Estimates › Pricing a job", 1), ("Parts › Ordering", 0)]
    assert {r["model"] for r in rows} == {"example/embed"}
    assert model.asked[1] == "Estimates › Pricing a job\n\nUse the labour list."
    assert rows[1]["embedding"] == as_vector([float(len(model.asked[1])), 1.0, 0.0])
    assert document_index.index_documents(model.embedder) == 0
    assert len(model.asked) == 3


def test_a_changed_section_is_embedded_again_and_a_removed_one_deleted(
    pool: db.DbPool, db_conn: db.DbConn, manual: Path,
) -> None:
    model = _Model()
    document_index.index_documents(model.embedder)
    (manual / "estimates.md").write_text(
        ESTIMATES.replace("labour list", "labour list and the parts margin"), encoding="utf-8")
    (manual / "parts.md").write_text("# Parts\n\n## Returns\n\nWithin 30 days.\n",
                                     encoding="utf-8")
    assert document_index.index_documents(model.embedder) == 2
    assert model.asked[3:] == ["Estimates › Pricing a job\n\n"
                               "Use the labour list and the parts margin.",
                               "Parts › Returns\n\nWithin 30 days."]
    assert [r["section"] for r in _rows(db_conn)] == [
        "Estimates", "Estimates › Pricing a job", "Parts › Returns"]


def test_another_model_embeds_everything_again(
    pool: db.DbPool, db_conn: db.DbConn, manual: Path,
) -> None:
    document_index.index_documents(_Model().embedder)
    assert document_index.index_documents(_Model("example/other").embedder) == 3
    assert {r["model"] for r in _rows(db_conn)} == {"example/other"}


def test_without_a_model_sections_are_kept_unembedded(
    pool: db.DbPool, db_conn: db.DbConn, manual: Path,
) -> None:
    assert document_index.index_documents(None) == 0
    assert [(r["model"], r["embedding"]) for r in _rows(db_conn)] == [(None, None)] * 3


def test_a_failed_embedding_is_left_for_the_next_tick(
    pool: db.DbPool, db_conn: db.DbConn, manual: Path,
) -> None:
    assert document_index.index_documents(_Model(failing=True).embedder) == 0
    assert all(r["embedding"] is None for r in _rows(db_conn))
    assert document_index.index_documents(_Model().embedder) == 3


def test_an_unreadable_document_deletes_nothing(
    pool: db.DbPool, db_conn: db.DbConn, manual: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    document_index.index_documents(None)
    monkeypatch.setattr(documents, "declared", lambda: {
        "screen_assistant": ["docs/manual"], "example:clerk": ["docs/gone.md"]})
    (manual / "parts.md").unlink()
    document_index.index_documents(None)
    assert len(_rows(db_conn)) == 3


def test_nothing_declared_leaves_nothing_indexed(
    pool: db.DbPool, db_conn: db.DbConn, manual: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    document_index.index_documents(None)
    monkeypatch.setattr(documents, "declared", dict)
    document_index.index_documents(None)
    assert _rows(db_conn) == []


def test_a_section_changed_while_embedding_keeps_no_stale_vector(
    pool: db.DbPool, db_conn: db.DbConn, manual: Path,
) -> None:
    document_index.index_documents(None)
    model = _Model()

    def embed_then_change(texts: list[str]) -> list[list[float]]:
        vectors = model.embed(texts)
        (manual / "parts.md").write_text(PARTS.replace("stock", "supplier"), encoding="utf-8")
        document_index.sync(document_index.declared_sections()[0])
        return vectors

    assert document_index.embed_pending(Embedder("example/embed", embed_then_change)) == 3
    unembedded = [r["section"] for r in _rows(db_conn) if r["embedding"] is None]
    assert unembedded == ["Parts › Ordering"]


def test_a_model_returning_too_few_vectors_stores_none(
    pool: db.DbPool, db_conn: db.DbConn, manual: Path,
) -> None:
    short = Embedder("example/embed", lambda texts: [[1.0, 0.0, 0.0]])
    assert document_index.index_documents(short) == 0
    assert all(r["embedding"] is None for r in _rows(db_conn))


def test_the_setting_names_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    assert build_embedder(Settings(embedding_model="")) is None
    calls: list[dict[str, Any]] = []

    class _Reply:
        data = [{"embedding": [0.5, 0.25]}]

    def embedding(**kwargs: Any) -> _Reply:
        calls.append(kwargs)
        return _Reply()

    import litellm

    monkeypatch.setattr(litellm, "embedding", embedding)
    embedder = build_embedder(Settings(embedding_model="openai/text-embedding-3-small",
                                       llm_call_timeout_s=7))
    assert embedder is not None and embedder.model == "openai/text-embedding-3-small"
    assert embedder.embed(["x" * 9000]) == [[0.5, 0.25]]
    assert calls[0]["model"] == "openai/text-embedding-3-small"
    assert calls[0]["timeout"] == 7 and len(calls[0]["input"][0]) == 8000
