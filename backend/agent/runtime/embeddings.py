"""Turning text into vectors for document search — ``EMBEDDING_MODEL``.

DERIVED FROM AGENT.md §7 → Models (the Embeddings row). Any model LiteLLM
supports (``openai/text-embedding-3-small``, ``cohere/embed-multilingual-v3.0``,
``voyage/voyage-3.5``); its provider's key is the same setting the chat models
use. Empty: no vectors — seats are given the contents of their documents instead
(``agent/seats/document_index.py``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from agent.settings import Settings

#: What one embedding call is given at most, per text: a long section is cut,
#: well inside every supported model's input limit.
MAX_CHARS = 8000


@dataclass(frozen=True)
class Embedder:
    """A model, and how to ask it for vectors — one per text, in order."""

    model: str
    embed: Callable[[list[str]], list[list[float]]]


def build_embedder(settings: Settings) -> Embedder | None:
    """The embedder ``EMBEDDING_MODEL`` names, or None when it names none."""
    if not settings.embedding_model:
        return None
    from agent.runtime.llm import export_provider_keys

    export_provider_keys(settings)
    model, timeout = settings.embedding_model, settings.llm_call_timeout_s

    def embed(texts: list[str]) -> list[list[float]]:
        import litellm

        reply = litellm.embedding(model=model, input=[t[:MAX_CHARS] for t in texts],
                                  timeout=timeout)
        return [list(item["embedding"]) for item in reply.data]

    return Embedder(model, embed)


def as_vector(values: list[float]) -> str:
    """A vector as pgvector reads it from text."""
    return "[" + ",".join(f"{v:.7g}" for v in values) + "]"
