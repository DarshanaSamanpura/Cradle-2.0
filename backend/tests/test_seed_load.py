"""Tests for the seed-loader script.

The SDK import is lazy, so these tests pass a fake FabricClient and never
require hippodb-agent-sdk to be installed.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from agent.seed.concepts import SeedConcept
from agent.settings import Settings
from scripts import seed_load as sl

# ── Fake client ────────────────────────────────────────────────────


class FakeClient:
    def __init__(self, existing: set[str] | None = None) -> None:
        self.existing = set(existing or set())
        self.ingested: list[tuple[str, SeedConcept]] = []
        self.ensured: list[str] = []

    def ensure_fabric(self, fabric: str) -> None:
        self.ensured.append(fabric)

    def list_concept_labels(self, fabric: str) -> set[str]:
        return set(self.existing)

    def ingest_concept(self, fabric: str, concept: SeedConcept) -> None:
        self.ingested.append((fabric, concept))
        self.existing.add(concept.label)


# ── concepts_to_load (pure) ────────────────────────────────────────


def test_concepts_to_load_filters_existing() -> None:
    desired = [
        SeedConcept(label="a", type="DOMAIN"),
        SeedConcept(label="b", type="DOMAIN"),
        SeedConcept(label="c", type="DOMAIN"),
    ]
    out = sl.concepts_to_load(desired, existing_labels={"b"})
    assert [c.label for c in out] == ["a", "c"]


def test_concepts_to_load_empty_existing_returns_all() -> None:
    desired = [SeedConcept(label="a", type="DOMAIN")]
    assert sl.concepts_to_load(desired, set()) == desired


def test_concepts_to_load_all_existing_returns_empty() -> None:
    desired = [SeedConcept(label="a", type="DOMAIN")]
    assert sl.concepts_to_load(desired, {"a"}) == []


# ── run() — single fabric ──────────────────────────────────────────


def test_run_single_fabric_loads_all_concepts(monkeypatch: pytest.MonkeyPatch) -> None:
    sample = [
        SeedConcept(label="bill payment", type="DOMAIN"),
        SeedConcept(label="account", type="DOMAIN"),
    ]
    monkeypatch.setattr(sl, "all_concepts", lambda: sample)

    settings = Settings(fabric_strategy="single")
    fake = FakeClient()
    summary = sl.run(settings, client=fake)

    assert summary["fabric"] == "local_acorn_shared"
    assert summary["loaded"] == 2
    assert summary["skipped"] == 0
    assert {c.label for _, c in fake.ingested} == {"bill payment", "account"}


def test_run_single_fabric_idempotent(monkeypatch: pytest.MonkeyPatch) -> None:
    sample = [SeedConcept(label="x", type="DOMAIN")]
    monkeypatch.setattr(sl, "all_concepts", lambda: sample)

    settings = Settings(fabric_strategy="single")
    fake = FakeClient(existing={"x"})
    summary = sl.run(settings, client=fake)

    assert summary["loaded"] == 0
    assert summary["skipped"] == 1
    assert fake.ingested == []


# ── run() — per-user fabric ────────────────────────────────────────


def test_run_per_user_namespaces_fabric(monkeypatch: pytest.MonkeyPatch) -> None:
    sample = [SeedConcept(label="x", type="DOMAIN")]
    monkeypatch.setattr(sl, "all_concepts", lambda: sample)

    settings = Settings(fabric_strategy="per-user")
    fake = FakeClient()
    summary = sl.run(settings, user_id="abc-123", client=fake)

    assert summary["fabric"] == "local_acorn_user_abc-123"
    assert fake.ingested[0][0] == "local_acorn_user_abc-123"


def test_run_per_user_requires_user_id() -> None:
    settings = Settings(fabric_strategy="per-user")
    with pytest.raises(ValueError, match="requires user_id"):
        sl.run(settings, user_id=None, client=FakeClient())


# ── run() — ensures the fabric exists first ────────────────────────


def test_run_ensures_fabric_before_touching_concepts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Covers the "fabric deleted out-of-band, then recreated" case: a
    missing fabric must be (re)created before we check/load concepts,
    never after."""
    sample = [SeedConcept(label="x", type="DOMAIN")]
    monkeypatch.setattr(sl, "all_concepts", lambda: sample)

    settings = Settings(fabric_strategy="single")
    fake = FakeClient()
    summary = sl.run(settings, client=fake)

    assert fake.ensured == [summary["fabric"]]


# ── argparse ───────────────────────────────────────────────────────


def test_build_parser_accepts_user_id() -> None:
    args = sl._build_parser().parse_args(["--user-id", "u42"])
    assert args.user_id == "u42"


def test_build_parser_default_user_id_none() -> None:
    args = sl._build_parser().parse_args([])
    assert args.user_id is None


# ── HippoDb logging (docs/protocols/LOGGING.md) ────────────────────
#
# _ensure_fabric_async / _list_concept_labels_async / _ingest_concept_async
# are the module-level async bodies _SdkAdapter delegates to (see
# scripts/seed_load.py's "Async call bodies" section). They take an
# injected ``client_cls`` so they're testable with a fake HippoClient-
# shaped class, with no dependency on hippodb-agent-sdk being installed
# or a real HippoDb server running.


class _RecordingHippoClient:
    """Fake stand-in for hippodb_agent.memory.client.HippoClient.

    Class-level knobs (``create_fabric_exc`` etc.) configure failure
    modes; every constructed instance is appended to ``instances`` so a
    test can assert ``close()`` was called even on the failure path.
    Use ``_make_client_cls()`` per test to avoid cross-test state leaking
    through these class attributes.
    """

    instances: list[Any] = []
    create_fabric_exc: Exception | None = None
    list_concepts_exc: Exception | None = None
    ingest_exc: Exception | None = None
    concepts: list[dict] = []

    def __init__(self, base_url: str, fabric: str) -> None:
        self.base_url = base_url
        self.fabric = fabric
        self.closed = False
        self.ingested: list[list[dict]] = []
        type(self).instances.append(self)

    async def create_fabric(self) -> dict:
        if self.create_fabric_exc is not None:
            raise self.create_fabric_exc
        return {"name": self.fabric}

    async def list_concepts(self, limit: int = 1000) -> dict:
        if self.list_concepts_exc is not None:
            raise self.list_concepts_exc
        return {"concepts": self.concepts}

    async def ingest(self, concepts: list[dict], *, skip_identity_check: bool = False) -> dict:
        if self.ingest_exc is not None:
            raise self.ingest_exc
        self.ingested.append(concepts)
        return {"concept": concepts[0]["label"], "factsSet": 1}

    async def close(self) -> None:
        self.closed = True


def _make_client_cls(**overrides: Any) -> type[_RecordingHippoClient]:
    """A fresh _RecordingHippoClient subclass, isolated per test."""
    return type("FakeHippoClient", (_RecordingHippoClient,), {"instances": [], **overrides})


# ── _ensure_fabric_async ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ensure_fabric_async_logs_created_true_on_success(caplog: pytest.LogCaptureFixture) -> None:
    cls = _make_client_cls()
    with caplog.at_level(logging.DEBUG, logger="hippodb.seed_load"):
        await sl._ensure_fabric_async(cls, "http://localhost:7700", "my_fabric")

    assert cls.instances[0].closed is True
    messages = [r.message for r in caplog.records]
    assert any("ENSURE_FABRIC" in m and "my_fabric" in m for m in messages if m.startswith("→"))
    assert any("created=True" in m for m in messages)
    assert not any(r.levelname == "ERROR" for r in caplog.records)


@pytest.mark.asyncio
async def test_ensure_fabric_async_swallows_failure_as_created_false(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Covers both the "already exists" idiom and a genuine failure that's
    indistinguishable from it here — per the module's own reasoning, a real
    failure resurfaces on the very next call (list_concept_labels), so this
    must stay non-exceptional: no raise, and no log.exception (ERROR)."""
    cls = _make_client_cls(create_fabric_exc=RuntimeError("already exists"))
    with caplog.at_level(logging.DEBUG, logger="hippodb.seed_load"):
        await sl._ensure_fabric_async(cls, "http://localhost:7700", "my_fabric")

    assert cls.instances[0].closed is True
    assert any("created=False" in r.message for r in caplog.records)
    assert not any(r.levelname == "ERROR" for r in caplog.records)


# ── _list_concept_labels_async ──────────────────────────────────────


@pytest.mark.asyncio
async def test_list_concept_labels_async_logs_count_on_success(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cls = _make_client_cls(concepts=[{"label": "a"}, {"label": "b"}])
    with caplog.at_level(logging.DEBUG, logger="hippodb.seed_load"):
        result = await sl._list_concept_labels_async(cls, "http://localhost:7700", "my_fabric")

    assert result == {"concepts": [{"label": "a"}, {"label": "b"}]}
    assert cls.instances[0].closed is True
    assert any("count=2" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_list_concept_labels_async_logs_exception_and_reraises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cls = _make_client_cls(list_concepts_exc=ConnectionError("HippoDb unreachable"))
    with caplog.at_level(logging.DEBUG, logger="hippodb.seed_load"), pytest.raises(ConnectionError):
        await sl._list_concept_labels_async(cls, "http://localhost:7700", "my_fabric")

    # close() still runs on the failure path (finally block).
    assert cls.instances[0].closed is True
    error_records = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(error_records) == 1
    assert "LIST_CONCEPTS" in error_records[0].message
    assert error_records[0].exc_info is not None


# ── _ingest_concept_async ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_ingest_concept_async_passes_aliases_and_logs_label(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cls = _make_client_cls()
    concept = SeedConcept(
        label="bill payment", type="DOMAIN", aliases=("facture", "invoice"), tags=("finance",)
    )
    with caplog.at_level(logging.DEBUG, logger="hippodb.seed_load"):
        await sl._ingest_concept_async(cls, "http://localhost:7700", "my_fabric", concept)

    instance = cls.instances[0]
    assert instance.closed is True
    sent = instance.ingested[0][0]
    assert sent["label"] == "bill payment"
    assert sent["aliases"] == ["facture", "invoice"]
    assert sent["tags"] == ["finance"]
    assert any("bill payment" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_ingest_concept_async_logs_exception_and_reraises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cls = _make_client_cls(ingest_exc=RuntimeError("server 500"))
    concept = SeedConcept(label="x", type="DOMAIN")
    with caplog.at_level(logging.DEBUG, logger="hippodb.seed_load"), pytest.raises(RuntimeError):
        await sl._ingest_concept_async(cls, "http://localhost:7700", "my_fabric", concept)

    assert cls.instances[0].closed is True
    error_records = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(error_records) == 1
    assert "INGEST" in error_records[0].message
    assert error_records[0].exc_info is not None
