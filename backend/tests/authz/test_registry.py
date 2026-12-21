"""Tests for agent/authz/registry.py.

The reconciler is pure, so most of this needs no database. The cases that do are
the ones where being wrong loses permission data rather than merely failing.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from agent.authz import registry as reg
from agent.db import DbConn


def cap(key: str, **overrides: object) -> reg.CapabilityRecord:
    base = {
        "key": key, "kind": "service", "module": "agent.services.employee.queries",
        "function": "list_employees", "risk_class": "read", "description": "List employees",
    }
    base.update(overrides)
    return reg.CapabilityRecord(**base)  # type: ignore[arg-type]


def stored(key: str, **overrides: object) -> reg.StoredCapability:
    base = {
        "key": key, "kind": "service", "module": "agent.services.employee.queries",
        "function": "list_employees", "risk_class": "read", "description": "List employees",
        "retired": False,
    }
    base.update(overrides)
    return reg.StoredCapability(**base)  # type: ignore[arg-type]


# ── reconcile ───────────────────────────────────────────────────────


def test_nothing_declared_nothing_stored() -> None:
    assert reg.reconcile([], []).is_empty


def test_new_capability_is_inserted() -> None:
    plan = reg.reconcile([cap("example_employee:read")], [])
    assert [c.key for c in plan.to_insert] == ["example_employee:read"]
    assert not plan.to_update and not plan.to_retire


def test_unchanged_capability_does_nothing() -> None:
    plan = reg.reconcile([cap("example_employee:read")], [stored("example_employee:read")])
    assert plan.is_empty


def test_changed_risk_class_is_an_update() -> None:
    plan = reg.reconcile(
        [cap("example_employee:read", risk_class="write")], [stored("example_employee:read")]
    )
    assert [c.key for c in plan.to_update] == ["example_employee:read"]


def test_renaming_the_python_function_is_an_update_not_a_delete() -> None:
    """The trap this design exists to avoid.

    Keyed on the function name, renaming list_employees to list_staff reads as a
    delete plus an insert — and every group grant pointing at the old row
    vanishes on the next startup. Keyed on the capability, it is an update to
    the implementation path and the grants survive.
    """
    plan = reg.reconcile(
        [cap("example_employee:read", function="list_staff")],
        [stored("example_employee:read", function="list_employees")],
    )
    assert [c.key for c in plan.to_update] == ["example_employee:read"]
    assert plan.to_retire == ()
    assert plan.to_insert == ()


def test_moving_a_capability_to_another_module_is_an_update() -> None:
    plan = reg.reconcile(
        [cap("example_employee:read", module="agent.services.staff.queries")],
        [stored("example_employee:read")],
    )
    assert [c.key for c in plan.to_update] == ["example_employee:read"]
    assert plan.to_retire == ()


def test_capability_absent_from_code_is_retired() -> None:
    plan = reg.reconcile([], [stored("example_employee:read")])
    assert plan.to_retire == ("example_employee:read",)


def test_already_retired_capability_is_not_retired_again() -> None:
    plan = reg.reconcile([], [stored("example_employee:read", retired=True)])
    assert plan.is_empty


def test_declaring_a_retired_capability_again_restores_it() -> None:
    """Reverting a deletion must bring the grants back with it — the row and
    everything attached to it are still there."""
    plan = reg.reconcile([cap("example_employee:read")], [stored("example_employee:read", retired=True)])
    assert [c.key for c in plan.to_restore] == ["example_employee:read"]
    assert plan.to_insert == ()


def test_retire_list_is_deterministic() -> None:
    plan = reg.reconcile([], [stored("b:x"), stored("a:x"), stored("c:x")])
    assert plan.to_retire == ("a:x", "b:x", "c:x")


# ── Events ──────────────────────────────────────────────────────────


def test_each_capability_emits_success_and_failure() -> None:
    events = reg.events_for(cap("example_employee:read"))
    assert [e.key for e in events] == [
        "example_employee.read.succeeded", "example_employee.read.failed",
    ]
    assert all(e.source_key == "example_employee:read" for e in events)


def test_derived_events_are_sorted() -> None:
    events = reg.derive_events([cap("b:read"), cap("a:read")])
    assert [e.key for e in events] == [
        "a.read.failed", "a.read.succeeded", "b.read.failed", "b.read.succeeded",
    ]


def test_event_reconciliation_retires_and_restores() -> None:
    event = reg.EventRecord(key="example_employee.read.succeeded", source_key="example_employee:read")
    assert reg.reconcile_events([event], []).to_insert == (event,)
    assert reg.reconcile_events([], [reg.StoredEvent(key=event.key)]).to_retire == (
        event.key,
    )
    restored = reg.reconcile_events(
        [event], [reg.StoredEvent(key=event.key, retired=True)]
    )
    assert restored.to_restore == (event,)


def test_event_description_change_is_an_update() -> None:
    """A capability's docstring is what an administrator reads in the catalog,
    so changing it must reach the stored event rather than being ignored."""
    plan = reg.reconcile_events(
        [reg.EventRecord(key="example_employee.read.succeeded", source_key="example_employee:read",
                         description="List employees — succeeded")],
        [reg.StoredEvent(key="example_employee.read.succeeded", source_key="example_employee:read",
                         description="List staff — succeeded")],
    )
    assert [e.key for e in plan.to_update] == ["example_employee.read.succeeded"]
    assert plan.to_insert == () and plan.to_retire == ()


# ── Loading ─────────────────────────────────────────────────────────


def test_missing_registry_is_fatal(tmp_path: Path) -> None:
    """A stale or absent registry denies capabilities the code declares, which
    reads as a permissions bug. Better to refuse to start and say so."""
    with pytest.raises(reg.RegistryUnavailable, match="missing"):
        reg.load(tmp_path / "nope.json")


def test_unparseable_registry_is_fatal(tmp_path: Path) -> None:
    path = tmp_path / "registry.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(reg.RegistryUnavailable, match="not valid JSON"):
        reg.load(path)


def test_the_shipped_registry_matches_the_code() -> None:
    """The committed registry.json is exactly what the scanner produces from the
    source today — so forgetting `make register-functions` fails here, not in a
    deployment whose startup sync retires a capability the code still declares.

    Since Task 6 the template ships its own capabilities (the authz_ admin
    services), so the registry is no longer empty."""
    from scripts import register_functions

    capabilities, events = reg.load()
    assert capabilities == register_functions.collect()
    assert events == reg.derive_events(capabilities)
    assert {c.key for c in capabilities} >= {"authz_capability:list", "authz_group:list"}


# ── Applying, against a real database ───────────────────────────────


def _write_registry(
    tmp_path: Path, capabilities: list[reg.CapabilityRecord], name: str = "registry.json"
) -> Path:
    """Write a registry file. `name` matters: tests that sync twice need two
    files, or the second write clobbers the first and both syncs see the same
    content."""
    path = tmp_path / name
    payload = {
        "version": 1,
        "capabilities": [c.__dict__ for c in capabilities],
        "events": [e.__dict__ for e in reg.derive_events(capabilities)],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_sync_inserts_capabilities_and_events(db_conn: DbConn, tmp_path: Path) -> None:
    path = _write_registry(tmp_path, [cap("example_employee:read"), cap("example_employee:update")])
    plan, event_plan = reg.sync(db_conn, path)

    assert len(plan.to_insert) == 2
    assert len(event_plan.to_insert) == 4
    with db_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM system_functions")
        assert cur.fetchone()["n"] == 2  # type: ignore[index]
        cur.execute("SELECT count(*) AS n FROM system_events")
        assert cur.fetchone()["n"] == 4  # type: ignore[index]


def test_sync_is_idempotent(db_conn: DbConn, tmp_path: Path) -> None:
    """It runs on every boot, so the second pass must find nothing to do."""
    path = _write_registry(tmp_path, [cap("example_employee:read")])
    reg.sync(db_conn, path)
    plan, event_plan = reg.sync(db_conn, path)
    assert plan.is_empty and event_plan.is_empty


def test_retiring_a_capability_preserves_its_grants(db_conn: DbConn, tmp_path: Path) -> None:
    """The reason retire-not-delete exists.

    A partial deploy or a rolled-back branch looks exactly like a deliberate
    removal. If absence cascaded the grants away, one of those silently destroys
    permission configuration that nobody chose to change.
    """
    path = _write_registry(tmp_path, [cap("example_employee:read")])
    reg.sync(db_conn, path)

    group_id = uuid.uuid4()
    with db_conn.cursor() as cur:
        cur.execute("INSERT INTO groups (id, name) VALUES (%s, 'analysts')", (group_id,))
        cur.execute(
            "INSERT INTO group_functions (group_id, function_id) "
            "SELECT %s, id FROM system_functions WHERE key = 'example_employee:read'",
            (group_id,),
        )
    db_conn.commit()

    # The capability disappears from the code.
    reg.sync(db_conn, _write_registry(tmp_path, [], name="empty.json"))

    with db_conn.cursor() as cur:
        cur.execute("SELECT retired_at FROM system_functions WHERE key = 'example_employee:read'")
        row = cur.fetchone()
        assert row is not None and row["retired_at"] is not None, "should be retired"
        cur.execute("SELECT count(*) AS n FROM group_functions WHERE group_id = %s", (group_id,))
        assert cur.fetchone()["n"] == 1, "the grant must survive"  # type: ignore[index]


def test_restoring_a_capability_reuses_the_row_and_its_grants(
    db_conn: DbConn, tmp_path: Path
) -> None:
    path = _write_registry(tmp_path, [cap("example_employee:read")])
    reg.sync(db_conn, path)
    with db_conn.cursor() as cur:
        cur.execute("SELECT id FROM system_functions WHERE key = 'example_employee:read'")
        original = cur.fetchone()["id"]  # type: ignore[index]

    reg.sync(db_conn, _write_registry(tmp_path, [], name="empty.json"))
    plan, _ = reg.sync(db_conn, path)

    assert [c.key for c in plan.to_restore] == ["example_employee:read"]
    with db_conn.cursor() as cur:
        cur.execute("SELECT id, retired_at FROM system_functions WHERE key = 'example_employee:read'")
        row = cur.fetchone()
    assert row is not None
    assert row["id"] == original, "the same row, so grants still point at it"
    assert row["retired_at"] is None


def test_sync_survives_a_concurrent_replica(db_conn: DbConn, tmp_path: Path) -> None:
    """Both replicas start together and both reconcile. The upsert is what stops
    the loser failing on the unique key."""
    plan = reg.reconcile([cap("example_employee:read")], [])
    reg._upsert_capabilities(db_conn, plan.to_insert)
    reg._upsert_capabilities(db_conn, plan.to_insert)
    db_conn.commit()
    with db_conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM system_functions WHERE key = 'example_employee:read'")
        assert cur.fetchone()["n"] == 1  # type: ignore[index]


def test_renaming_in_practice_keeps_the_same_row(db_conn: DbConn, tmp_path: Path) -> None:
    """End to end, against the database: the rename trap does not fire."""
    reg.sync(db_conn, _write_registry(
        tmp_path, [cap("example_employee:read", function="list_employees")], name="before.json"))
    with db_conn.cursor() as cur:
        cur.execute("SELECT id FROM system_functions WHERE key = 'example_employee:read'")
        original = cur.fetchone()["id"]  # type: ignore[index]

    reg.sync(db_conn, _write_registry(
        tmp_path, [cap("example_employee:read", function="list_staff")], name="renamed.json"))

    with db_conn.cursor() as cur:
        cur.execute("SELECT id, function, retired_at FROM system_functions WHERE key = 'example_employee:read'")
        row = cur.fetchone()
    assert row is not None
    assert row["id"] == original
    assert row["function"] == "list_staff"
    assert row["retired_at"] is None


# ── Scanning declarations (scripts/register_functions.py) ───────────


def _scan(tmp_path: Path, source: str) -> list[reg.CapabilityRecord]:
    from scripts import register_functions

    services = tmp_path / "agent" / "services"
    services.mkdir(parents=True)
    (services / "things.py").write_text(source, encoding="utf-8")
    return register_functions.collect(tmp_path / "agent")


def test_the_scanner_records_how_a_capability_was_declared(tmp_path: Path) -> None:
    [created, read] = _scan(tmp_path, '''
@requires("thing:create", risk="write", entity_from_result="id", audit_fields=("name", "size"))
def create_thing(principal, name): ...

@requires("thing:read", risk="read", entity="thing_id")
def read_thing(principal, thing_id): ...
''')
    assert (created.entity, created.entity_from_result, created.audit_fields) == (
        None, "id", ("name", "size"))
    assert (read.entity, read.entity_from_result, read.audit_fields) == ("thing_id", None, ())


def test_the_description_is_the_whole_first_paragraph(tmp_path: Path) -> None:
    [record] = _scan(tmp_path, '''
@requires("thing:read", risk="read")
def read_thing(principal):
    """Read a thing — only one you may see, and only
    while it exists.

    Implementation detail nobody browsing the catalog needs.
    """
''')
    assert record.description == "Read a thing — only one you may see, and only while it exists."


def test_computed_audit_fields_are_rejected(tmp_path: Path) -> None:
    from scripts import register_functions

    with pytest.raises(register_functions.RegistryError, match="audit_fields"):
        _scan(tmp_path, '''
@requires("thing:read", risk="read", audit_fields=FIELDS)
def read_thing(principal): ...
''')


def test_declaration_fields_survive_the_file(tmp_path: Path) -> None:
    from scripts import register_functions

    record = cap("thing:create", entity_from_result="id", audit_fields=("name",))
    path = tmp_path / "registry.json"
    path.write_text(register_functions.render([record]), encoding="utf-8")
    assert reg.load(path)[0] == [record]


def test_declaration_fields_do_not_make_a_stored_row_stale() -> None:
    """The database does not store them, so they must not trigger an update on
    every boot."""
    plan = reg.reconcile([cap("example_employee:read", audit_fields=("department",))],
                         [stored("example_employee:read")])
    assert plan.is_empty


def test_the_scanner_records_a_ledger_declaration(tmp_path: Path) -> None:
    [record] = _scan(tmp_path, '''
@requires("example_run:prepare", risk="write", ledger={"prepared_total": "total"})
def prepare(principal, total): ...
''')
    assert record.ledger == {"prepared_total": "total"}


def test_a_computed_ledger_is_rejected(tmp_path: Path) -> None:
    from scripts import register_functions

    with pytest.raises(register_functions.RegistryError, match="ledger"):
        _scan(tmp_path, '''
@requires("example_run:prepare", risk="write", ledger=LEDGER)
def prepare(principal, total): ...
''')


def test_the_scanner_records_a_constant_ledger_amount(tmp_path: Path) -> None:
    [record] = _scan(tmp_path, '''
@requires("example_mail:send", risk="external", ledger={"messages_sent": 1})
def send(principal, to): ...
''')
    assert record.ledger == {"messages_sent": 1}


def test_the_scanner_records_related_cases(tmp_path: Path) -> None:
    [record] = _scan(tmp_path, '''
@requires("example_run:add", risk="write", entity="run_id", related={"example_invoice": "invoice_ids"})
def add(principal, run_id, invoice_ids): ...
''')
    assert record.related == {"example_invoice": "invoice_ids"}
