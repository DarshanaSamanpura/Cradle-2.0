"""The documents seats know, indexed for search by meaning.

DERIVED FROM CRADLE-DECISIONS.md #107. The project names the documents in
``agent/knowledge.py`` (``agent/seats/documents.py`` reads and splits them);
this module keeps ``document_sections`` the same as those documents, one row per
section, and the ``document_index`` job embeds what is new or changed:

* a new section is inserted, a changed one updated, a removed one deleted;
* a section is embedded once by ``EMBEDDING_MODEL`` and again only when it
  changes or the model does — rows say which model embedded them;
* a declared path unreadable at a tick deletes nothing that tick;
* a failed embedding is left for the next tick.

The model is never called inside a unit of work (CRADLE-DECISIONS.md #47). A
system job — not a capability: nothing here is reachable by a caller. Searching
is ``agent/runtime/document_tools.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from agent.runtime.embeddings import Embedder, as_vector
from agent.seats import documents
from agent.seats.documents import DocumentError, Section
from agent.transactions import connection, transactional

log = logging.getLogger("agent.document_index")

#: How many sections one job tick embeds.
BATCH = 50


def declared_sections() -> tuple[list[Section], bool]:
    """Every section of every declared document, once each, and whether every
    declared path could be read this tick."""
    found: dict[tuple[str, str], Section] = {}
    readable = True
    for key, paths in documents.declared().items():
        try:
            for section in documents.sections(paths):
                found.setdefault((section.doc, section.section), section)
        except (DocumentError, OSError, UnicodeDecodeError):
            log.exception("documents for %r unreadable — nothing deleted this tick", key)
            readable = False
    return list(found.values()), readable


def _positions(found: Iterable[Section]) -> dict[tuple[str, str], int]:
    """Each section's place in its document."""
    places: dict[tuple[str, str], int] = {}
    counts: dict[str, int] = {}
    for section in found:
        places[(section.doc, section.section)] = counts.get(section.doc, 0)
        counts[section.doc] = counts.get(section.doc, 0) + 1
    return places


@transactional
def sync(found: list[Section], delete: bool = True) -> None:
    """Make ``document_sections`` hold exactly ``found``: insert, update a changed
    section (its embedding cleared), and — when ``delete`` — delete the rest."""
    places = _positions(found)
    with connection().cursor() as cur:
        cur.executemany(
            "INSERT INTO document_sections (doc, section, body, fingerprint, position) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (doc, section) DO UPDATE SET "
            "body = EXCLUDED.body, fingerprint = EXCLUDED.fingerprint, "
            "position = EXCLUDED.position, "
            "model = CASE WHEN document_sections.fingerprint = EXCLUDED.fingerprint "
            "  THEN document_sections.model END, "
            "embedding = CASE WHEN document_sections.fingerprint = EXCLUDED.fingerprint "
            "  THEN document_sections.embedding END, "
            "updated_at = CASE WHEN document_sections.fingerprint = EXCLUDED.fingerprint "
            "  THEN document_sections.updated_at ELSE now() END "
            "WHERE document_sections.fingerprint <> EXCLUDED.fingerprint "
            "OR document_sections.position <> EXCLUDED.position",
            [(s.doc, s.section, s.body, s.fingerprint, places[(s.doc, s.section)])
             for s in found])
        if delete:
            cur.execute(
                "DELETE FROM document_sections WHERE NOT ((doc, section) IN "
                "(SELECT * FROM unnest(%s::text[], %s::text[])))",
                ([s.doc for s in found], [s.section for s in found]))


@transactional
def _unembedded(model: str, limit: int) -> list[Any]:
    with connection().cursor() as cur:
        cur.execute(
            "SELECT id, section, body, fingerprint FROM document_sections "
            "WHERE embedding IS NULL OR model IS DISTINCT FROM %s "
            "ORDER BY doc, position LIMIT %s", (model, limit))
        return list(cur.fetchall())


@transactional
def _store(model: str, rows: list[Any], vectors: list[list[float]]) -> None:
    """Keep each vector unless its section changed while it was being embedded."""
    with connection().cursor() as cur:
        cur.executemany(
            "UPDATE document_sections SET model = %s, embedding = %s::vector, "
            "embedded_at = now() WHERE id = %s AND fingerprint = %s",
            [(model, as_vector(v), r["id"], r["fingerprint"])
             for r, v in zip(rows, vectors, strict=True)])


def embedding_text(section: str, body: str) -> str:
    """What is embedded for a section: its name, then its text."""
    return f"{section}\n\n{body}"


def embed_pending(embedder: Embedder, limit: int = BATCH) -> int:
    """Embed up to ``limit`` sections not yet embedded by this model. How many."""
    rows = _unembedded(embedder.model, limit)
    if not rows:
        return 0
    vectors = embedder.embed([embedding_text(r["section"], r["body"]) for r in rows])
    if len(vectors) != len(rows):
        raise RuntimeError(f"{embedder.model} returned {len(vectors)} vectors "
                           f"for {len(rows)} sections")
    _store(embedder.model, rows, vectors)
    return len(rows)


def index_documents(embedder: Embedder | None, limit: int = BATCH) -> int:
    """The ``document_index`` job: bring ``document_sections`` in line with the
    declared documents, then embed up to ``limit`` of them. How many it embedded;
    a failed embedding is logged and left for the next tick."""
    found, readable = declared_sections()
    sync(found, delete=readable)
    if embedder is None:
        return 0
    try:
        return embed_pending(embedder, limit)
    except Exception:  # noqa: BLE001 — the provider is down or refused: next tick
        log.exception("embedding document sections with %s failed — retried next tick",
                      embedder.model)
        return 0


# ── What a seat may search ──────────────────────────────────────────


@transactional
def known_by(seat_id: str) -> list[str]:
    """The documents an agent seat knows: those ``agent/knowledge.py`` names for
    its kind or its template position. An unreadable path adds nothing."""
    with connection().cursor() as cur:
        cur.execute("SELECT seat_kind, template_ref FROM positions "
                    "WHERE id = %s AND seat_type = 'agent'", (seat_id,))
        seat = cur.fetchone()
    if seat is None:
        return []
    declared = documents.declared()
    found: set[str] = set()
    for key in documents.seat_keys(seat) & declared.keys():
        for path in declared[key]:
            try:
                found |= set(documents.doc_names(path))
            except (DocumentError, OSError):
                log.exception("documents for %r unreadable", key)
    return sorted(found)


@transactional
def nearest(docs: list[str], model: str, vector: list[float], limit: int) -> list[Any]:
    """The sections of ``docs`` closest in meaning to ``vector``, embedded by
    ``model``, nearest first, with their similarity (1 is the same meaning)."""
    with connection().cursor() as cur:
        cur.execute(
            "SELECT doc, section, body, 1 - (embedding <=> %s::vector) AS similarity "
            "FROM document_sections WHERE doc = ANY(%s) AND model = %s "
            "AND embedding IS NOT NULL ORDER BY embedding <=> %s::vector LIMIT %s",
            (as_vector(vector), docs, model, as_vector(vector), limit))
        return list(cur.fetchall())


@transactional
def contents(docs: list[str]) -> list[Any]:
    """Every section name of ``docs``, in document order."""
    with connection().cursor() as cur:
        cur.execute("SELECT doc, section FROM document_sections WHERE doc = ANY(%s) "
                    "ORDER BY doc, position", (docs,))
        return list(cur.fetchall())


@transactional
def section(docs: list[str], name: str) -> Any:
    """One section of ``docs`` by its name, or None."""
    with connection().cursor() as cur:
        cur.execute("SELECT doc, section, body FROM document_sections "
                    "WHERE doc = ANY(%s) AND section = %s ORDER BY doc LIMIT 1", (docs, name))
        return cur.fetchone()
