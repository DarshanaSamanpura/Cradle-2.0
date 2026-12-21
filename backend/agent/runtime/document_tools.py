"""``search_documents`` and ``read_document`` — a seat reads the documents it knows.

DERIVED FROM CRADLE-DECISIONS.md #107. Runtime tools, not capabilities, like the
memory tools: they read only the documents ``agent/knowledge.py`` names for the
seat's kind or template position — reviewed code, never a record and never anyone's
data — and change nothing. A seat that knows no documents gets neither.

Search is by meaning, through ``EMBEDDING_MODEL``: the question is embedded and
the nearest sections come back with their text, whatever language either is in.
Without a model, before the index has embedded anything, or when the model fails,
the seat gets the contents instead and reads a section by its name.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from hippodb_agent.tools.base import BaseTool

from agent import transactions
from agent.runtime.embeddings import Embedder
from agent.seats import document_index, documents

#: Said in both tools' descriptions: what is read here is looked up again, never kept
#: in memory, where it would go stale when the document changes (CRADLE-DECISIONS.md #108).
LOOKED_UP = (" What you read here is looked up, never remembered: if it helps, remember "
             "which section answered — its name — never its steps or text, and look it up "
             "again next time.")

log = logging.getLogger(__name__)

#: How many sections a search returns, and how much of each.
RESULTS = 3
TEXT_MAX = 4000
#: How many section names the contents give at most.
CONTENTS_MAX = 300


@dataclass(frozen=True)
class Scope:
    """What one seat may read, and how its questions are embedded."""

    docs: list[str]
    embedder: Embedder | None


def _text(body: str) -> str:
    return body if len(body) <= TEXT_MAX else body[:TEXT_MAX] + " … (read_document for the rest)"


def _contents(scope: Scope) -> dict[str, Any]:
    rows = document_index.contents(scope.docs)
    return {"note": "These are the sections of the documents you know. Read the one that "
                    "fits with read_document, giving its name exactly.",
            "sections": [r["section"] for r in rows[:CONTENTS_MAX]],
            "more": max(0, len(rows) - CONTENTS_MAX)}


def search(scope: Scope, question: str) -> dict[str, Any]:
    """The sections nearest in meaning to ``question``, or the contents."""
    if scope.embedder is None:
        return _contents(scope)
    try:
        [vector] = scope.embedder.embed([question])
    except Exception:  # noqa: BLE001 — the provider is down: the contents still help
        log.exception("embedding a question with %s failed", scope.embedder.model)
        return _contents(scope)
    rows = document_index.nearest(scope.docs, scope.embedder.model, vector, RESULTS)
    if not rows:
        return _contents(scope)
    return {"sections": [{"section": r["section"], "document": r["doc"],
                          "similarity": round(float(r["similarity"]), 3),
                          "text": _text(r["body"])} for r in rows]}


def read(scope: Scope, name: str) -> dict[str, Any]:
    """One section in full, by its name."""
    row = document_index.section(scope.docs, name)
    if row is None:
        return {"error": f"no section named {name!r} in your documents — search_documents "
                         "gives the names"}
    return {"section": row["section"], "document": row["doc"], "text": row["body"]}


class _DocumentTool(BaseTool):
    always_on = True

    def __init__(self, scope: Scope) -> None:
        super().__init__()
        self._scope = scope

    async def _answer(self, fn: Any, arg: str) -> Any:
        try:
            return await asyncio.to_thread(fn, self._scope, arg)
        except Exception:  # noqa: BLE001 — the turn goes on; the model says it failed
            log.exception("%s failed", self.name)
            return {"error": "the documents could not be read just now"}


class SearchDocuments(_DocumentTool):
    """Search the documents the seat knows."""

    name = "search_documents"
    description = (
        "Search the documents your seat knows — this system's manual, your policies — "
        "for what you need. Ask in plain words, in any language; it returns the sections "
        "closest in meaning, with their text. Answer from that text. When none of it "
        "answers the question, read a section by its name with read_document, or say "
        "plainly that the documents do not say." + LOOKED_UP)
    input_schema = {
        "type": "object",
        "properties": {"question": {"type": "string",
                                    "description": "What you need to know, in plain words."}},
        "required": ["question"],
    }

    async def execute(self, inp: dict) -> Any:
        question = str(inp.get("question") or "").strip()
        if not question:
            return {"error": "give the question"}
        return await self._answer(search, question)


class ReadDocument(_DocumentTool):
    """Read one section of a document the seat knows, in full."""

    name = "read_document"
    description = (
        "Read one section of the documents your seat knows, in full, by its exact name "
        "as search_documents gives it (\"Estimates › Pricing a job\")." + LOOKED_UP)
    input_schema = {
        "type": "object",
        "properties": {"section": {"type": "string", "description": "The section's name."}},
        "required": ["section"],
    }

    async def execute(self, inp: dict) -> Any:
        name = str(inp.get("section") or "").strip()
        if not name:
            return {"error": "give the section's name"}
        return await self._answer(read, name)


async def for_seat(seat_id: str, embedder: Embedder | None) -> list[BaseTool]:
    """The document tools for an agent seat — none when it knows no documents."""
    if not documents.declared() or not transactions.available():
        return []
    docs = await asyncio.to_thread(document_index.known_by, seat_id)
    if not docs:
        return []
    scope = Scope(docs, embedder)
    return [SearchDocuments(scope), ReadDocument(scope)]
