"""Idempotent fabric seeder.

Run: ``make seed`` (calls ``python backend/scripts/seed_load.py``).

Reads ``agent.seed.concepts.CONCEPTS`` and uploads each concept to a
HippoDb fabric. Idempotent — re-running is a no-op when concepts are
already present. Also ensures the fabric itself exists before touching
concepts — safe to call against a brand-new fabric OR one that existed
and was deleted out-of-band; either way it's (re)created and reseeded.

The actual SDK import is **lazy** (inside ``_load_client``) so this script
is importable in test contexts where the SDK isn't installed. Tests pass
a fake client via ``run(...)``.

Per-user agents: pass ``--user-id <id>`` to seed that user's fabric.
Single agents: omit ``--user-id``; seeds the shared fabric.

DERIVED FROM AGENT.md §4 (Domain knowledge — seed) and §6 (Memory model).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Iterable
from typing import Any, Protocol

from agent.fabric import resolve_fabric_name, shared_fabric_name
from agent.logging_config import log_req, log_res
from agent.seed.concepts import SeedConcept, all_concepts
from agent.settings import Settings

log = logging.getLogger("hippodb.seed_load")


class FabricClient(Protocol):
    """Minimal interface seed_load needs from a HippoDb client.

    The real SDK client implements a richer surface; we only require these
    methods so tests can supply trivial fakes.

    Note on ``ingest_concept``: the real adapter (``_SdkAdapter`` in
    ``_load_client``) calls ``HippoClient.ingest()`` from
    ``hippodb_agent.memory.client`` directly, passing ``aliases`` as a
    first-class field in the concept dict so identity-dedup can match
    cross-locale duplicates on alias as well as label.

    Note on ``ensure_fabric``: the real adapter calls
    ``HippoClient.create_fabric()`` and swallows the "already exists"
    failure — the SDK's own established idiom (``AgentRunner._initialize()``
    does the same). This makes ``run()`` safe to call against a fabric that
    was deleted out-of-band: it gets silently recreated (empty) and then
    reseeded by the rest of ``run()``, same as a brand-new fabric.
    """

    def ensure_fabric(self, fabric: str) -> None: ...
    def list_concept_labels(self, fabric: str) -> set[str]: ...
    def ingest_concept(self, fabric: str, concept: SeedConcept) -> None: ...


# ── Async call bodies (module-level, not nested closures) ───────────
#
# These used to be defined as async closures nested inside _SdkAdapter's
# methods, which are themselves nested inside _load_client(). Pulling them
# out as top-level functions makes each one directly unit-testable with a
# fake client class, with no dependency on hippodb-agent-sdk being
# installed and no need to construct a whole _SdkAdapter/_load_client just
# to exercise one call's logging behavior.
#
# ``client_cls`` is whatever HippoClient class the caller resolved (real
# SDK class in production, a fake in tests) — injected rather than
# imported here so these functions never import the SDK themselves.


async def _ensure_fabric_async(client_cls: Any, base_url: str, fabric: str) -> None:
    c = client_cls(base_url, fabric)
    try:
        log_req(log, "ENSURE_FABRIC", fabric)
        await c.create_fabric()
        log_res(log, "ENSURE_FABRIC", fabric, created=True)
    except Exception:
        # Already exists is the common case here — the SDK's own
        # established idiom (AgentRunner._initialize() does the same). We
        # can't tell "already exists" apart from a genuine failure from
        # the exception alone, so this stays non-exceptional (a logged
        # result, not a logged error): any real failure (auth, network)
        # surfaces on the very next call below instead, since a genuinely
        # down HippoDb would fail list_concept_labels() too.
        log_res(log, "ENSURE_FABRIC", fabric, created=False)
    finally:
        await c.close()


async def _list_concept_labels_async(client_cls: Any, base_url: str, fabric: str) -> dict:
    c = client_cls(base_url, fabric)
    try:
        log_req(log, "LIST_CONCEPTS", fabric)
        result = await c.list_concepts(limit=1000)
        log_res(log, "LIST_CONCEPTS", fabric, count=len(result.get("concepts", [])))
        return result  # type: ignore[no-any-return]
    except Exception:
        log.exception("LIST_CONCEPTS failed for fabric=%s", fabric)
        raise
    finally:
        await c.close()


async def _ingest_concept_async(
    client_cls: Any, base_url: str, fabric: str, concept: SeedConcept
) -> None:
    c = client_cls(base_url, fabric)
    try:
        log_req(log, "INGEST", fabric, label=concept.label)
        await c.ingest(
            [
                {
                    "label": concept.label,
                    "type": concept.type,
                    "description": concept.description,
                    "tags": list(concept.tags),
                    "aliases": list(concept.aliases),
                }
            ],
            skip_identity_check=True,
        )
        log_res(log, "INGEST", fabric, label=concept.label)
    except Exception:
        log.exception("INGEST failed for fabric=%s label=%s", fabric, concept.label)
        raise
    finally:
        await c.close()


# ── Pure helper: which concepts need to be uploaded? ────────────────


def concepts_to_load(
    desired: Iterable[SeedConcept], existing_labels: set[str]
) -> list[SeedConcept]:
    """Return concepts whose label is not already present in the fabric."""
    return [c for c in desired if c.label not in existing_labels]


# ── Lazy SDK import ─────────────────────────────────────────────────


def _load_client(settings: Settings) -> FabricClient:  # pragma: no cover - SDK boundary
    """Import the SDK and return a sync-wrapped HippoDb client.

    Lazy so the test suite can run without the SDK installed.

    HippoClient (hippodb_agent.memory.client) is fully async. _SdkAdapter
    bridges it to the sync FabricClient protocol via asyncio.run(), which is
    safe here because seed_load.run() is always called either from the CLI
    (no event loop) or from asyncio.to_thread() (a thread without a loop).
    """
    try:
        import hippodb_agent.memory.client  # noqa: F401
    except ImportError as e:
        raise SystemExit(
            "hippodb-agent-sdk is not installed. Run `make install` "
            "to pull it from PyPI."
        ) from e

    from agent.hippo import open_client

    def opened(base_url: str, fabric: str) -> Any:
        return open_client(base_url, fabric, settings.hippodb_api_key)

    class _SdkAdapter:
        def __init__(self, base_url: str) -> None:
            self._base_url = base_url

        def ensure_fabric(self, fabric: str) -> None:
            asyncio.run(_ensure_fabric_async(opened, self._base_url, fabric))

        def list_concept_labels(self, fabric: str) -> set[str]:
            data = asyncio.run(
                _list_concept_labels_async(opened, self._base_url, fabric)
            )
            return {item["label"] for item in data.get("concepts", [])}

        def ingest_concept(self, fabric: str, concept: SeedConcept) -> None:
            asyncio.run(
                _ingest_concept_async(opened, self._base_url, fabric, concept)
            )

    return _SdkAdapter(settings.hippodb_url)


# ── Orchestrator (testable with a fake client) ──────────────────────


def run(
    settings: Settings,
    *,
    user_id: str | None = None,
    client: FabricClient | None = None,
    fabric: str | None = None,
) -> dict[str, Any]:
    """Seed the appropriate fabric. Returns a summary dict.

    Tests pass ``client=FakeClient()``. Real CLI passes ``client=None`` so
    ``_load_client`` is invoked. ``fabric`` names the fabric outright — an agent
    seat's (``positions.fabric_name``), seeded by the agent runtime on first use.
    """
    fabric_name = fabric or (
        resolve_fabric_name(settings, user_id)
        if settings.is_per_user
        else shared_fabric_name(settings)
    )
    if client is None:
        client = _load_client(settings)

    client.ensure_fabric(fabric_name)
    existing = client.list_concept_labels(fabric_name)
    pending = concepts_to_load(all_concepts(), existing)
    for concept in pending:
        client.ingest_concept(fabric_name, concept)

    return {
        "fabric": fabric_name,
        "existing": len(existing),
        "loaded": len(pending),
        "skipped": len(all_concepts()) - len(pending),
    }


# ── CLI entrypoint ──────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Seed HippoDb fabric with AGENT.md §4 concepts.")
    p.add_argument(
        "--user-id",
        default=None,
        help="Required when fabric_strategy=per-user; the target user's id.",
    )
    return p


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - I/O
    args = _build_parser().parse_args(argv)
    settings = Settings()
    if settings.is_per_user and not args.user_id:
        print("ERROR: --user-id is required for per-user fabric_strategy.", file=sys.stderr)
        return 2
    summary = run(settings, user_id=args.user_id)
    print(
        f"Seeded fabric {summary['fabric']!r}: "
        f"loaded={summary['loaded']}, skipped={summary['skipped']}, "
        f"existing_before={summary['existing']}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
