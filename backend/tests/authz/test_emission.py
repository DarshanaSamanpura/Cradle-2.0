"""@requires emits — one event per call, on success and on failure alike.

Exercised against the fixture employee domain, since the template ships no real
service functions.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator

import pytest

from agent.authz import NotPermitted, Permissions, Principal, requires
from agent.authz import capabilities as capabilities_mod
from agent.events import emission
from agent.events.emission import held_until_commit
from tests.conftest import ListBus
from tests.fixtures.services import employee


def allowed(*keys: str, principal_id: str = "alice") -> Principal:
    return Principal(id=principal_id, kind="human").with_permissions(
        Permissions(capabilities=frozenset(keys))
    )


@pytest.fixture(autouse=True)
def _isolate_declarations() -> Iterator[None]:
    saved = dict(capabilities_mod._DECLARATIONS)
    yield
    capabilities_mod._DECLARATIONS.clear()
    capabilities_mod._DECLARATIONS.update(saved)


def test_a_successful_call_emits_one_succeeded_event(bus: ListBus) -> None:
    employee.update_employee(allowed("example_employee:update"), "e1", department="finance")

    [event] = bus.published
    assert (event.key, event.header.actor.id, event.header.entity.type) == (
        "example_employee.update.succeeded", "alice", "example_employee",
    )
    assert event.header.source == "tests.fixtures.services.employee.commands.update_employee"


def test_the_declared_entity_id_is_carried(bus: ListBus) -> None:
    employee.update_employee(allowed("example_employee:update"), employee_id="e9", department="x")
    assert bus.published[0].header.entity.id == "e9"


def test_no_entity_declared_means_none(bus: ListBus) -> None:
    employee.list_employees(allowed("example_employee:read"), department="finance")
    assert bus.published[0].header.entity.id is None


def test_a_denial_emits_one_failed_event(bus: ListBus) -> None:
    """"Who tried and was refused" is exactly what an audit trail is for."""
    with pytest.raises(NotPermitted):
        employee.archive_employee(allowed("example_employee:read"), "e3")

    [event] = bus.published
    assert (event.key, event.header.failure, event.header.entity.id) == (
        "example_employee.archive.failed", "NotPermitted", "e3",
    )


def test_an_exception_in_the_body_emits_failed_and_still_propagates(bus: ListBus) -> None:
    @requires("example_report:build")
    def build(principal: Principal) -> None:
        raise LookupError("no such report")

    with pytest.raises(LookupError):
        build(allowed("example_report:build"))
    assert bus.outcomes == [("example_report:build", "failed")]
    assert bus.published[0].header.failure == "LookupError"


def test_the_event_is_emitted_after_the_body_returns(bus: ListBus) -> None:
    """Publish after commit: a capability that commits its own work has
    committed before anyone hears about it."""
    seen_during_call: list[int] = []

    @requires("example_report:build")
    def build(principal: Principal) -> None:
        seen_during_call.append(len(bus.published))

    build(allowed("example_report:build"))
    assert seen_during_call == [0] and len(bus.published) == 1


def test_async_capabilities_emit_too(bus: ListBus) -> None:
    principal = allowed("example_employee:get", "example_employee:read")
    assert asyncio.run(employee.get_employee(principal, "e2")) is not None

    assert ("example_employee:get", "succeeded") in bus.outcomes
    get_event = next(e for e in bus.published if e.header.capability == "example_employee:get")
    assert get_event.header.entity.id == "e2"


def test_async_denial_emits_failed(bus: ListBus) -> None:
    with pytest.raises(NotPermitted):
        asyncio.run(employee.get_employee(allowed("example_employee:read"), "e2"))
    assert bus.outcomes == [("example_employee:get", "failed")]


def test_a_broken_bus_never_fails_the_call() -> None:
    class Broken(ListBus):
        def publish(self, event: object) -> None:
            raise ConnectionError("bus down")

    previous = emission.installed()
    emission.install(Broken())
    try:
        rows = employee.list_employees(allowed("example_employee:read"))
    finally:
        emission.install(previous)
    assert len(rows) == 3


def test_a_rolled_back_transaction_publishes_no_success(bus: ListBus) -> None:
    principal = allowed("example_employee:update")
    with pytest.raises(RuntimeError), held_until_commit():
        employee.update_employee(principal, "e1", department="finance")
        raise RuntimeError("commit failed")
    assert bus.published == []


def test_entity_must_name_a_real_parameter() -> None:
    with pytest.raises(TypeError, match="entity='employee_id'"):

        @requires("example_employee:get", entity="employee_id")
        def f(principal: Principal, record_id: str) -> None: ...


def test_entity_cannot_be_the_principal() -> None:
    with pytest.raises(TypeError, match="other than the principal"):

        @requires("example_employee:get", entity="principal")
        def f(principal: Principal) -> None: ...


def test_a_call_that_cannot_bind_still_fails_as_a_type_error(bus: ListBus) -> None:
    with pytest.raises(TypeError):
        employee.update_employee(allowed("example_employee:update"), "e1", "e2", "e3")  # type: ignore[call-arg]
    assert bus.published[0].header.entity.id is None


# ── What the event carries ──────────────────────────────────────────


def test_the_return_value_is_the_body(bus: ListBus) -> None:
    rows = employee.list_employees(allowed("example_employee:read"), department="finance")
    assert bus.published[0].body == rows


def test_a_failed_call_has_no_body(bus: ListBus) -> None:
    with pytest.raises(NotPermitted):
        employee.list_employees(allowed())
    assert bus.published[0].body is None


def test_entity_from_result_references_what_the_call_created(bus: ListBus) -> None:
    """A transfer's meaningful reference is the transfer it made."""

    @requires("example_account:transfer", risk="irreversible", entity_from_result="id")
    def transfer(principal: Principal, source: str, target: str) -> dict[str, str]:
        return {"id": "T-889", "source": source, "target": target}

    transfer(allowed("example_account:transfer"), "ACC-1", "ACC-2")
    header = bus.published[0].header
    assert (header.entity.type, header.entity.id) == ("example_account", "T-889")


def test_entity_from_result_reads_attributes_too(bus: ListBus) -> None:
    class Made:
        id = 7

    @requires("example_report:build", entity_from_result="id")
    def build(principal: Principal) -> Made:
        return Made()

    build(allowed("example_report:build"))
    assert bus.published[0].header.entity.id == "7"


def test_entity_from_result_is_none_when_the_call_fails(bus: ListBus) -> None:
    @requires("example_account:transfer", entity_from_result="id")
    def transfer(principal: Principal) -> dict[str, str]:
        return {"id": "T-1"}

    with pytest.raises(NotPermitted):
        transfer(allowed())
    assert bus.published[0].header.entity.id is None


def test_entity_and_entity_from_result_are_exclusive() -> None:
    with pytest.raises(TypeError, match="not both"):

        @requires("example_account:transfer", entity="source", entity_from_result="id")
        def transfer(principal: Principal, source: str) -> None: ...


def test_audit_fields_are_recorded_on_the_declaration() -> None:
    @requires("example_account:transfer", audit_fields=("status", "currency"))
    def transfer(principal: Principal) -> None: ...

    spec = capabilities_mod.capability_of(transfer)
    assert spec is not None and spec.audit_fields == ("status", "currency")


# ── Correlation ─────────────────────────────────────────────────────


def test_nested_capabilities_share_one_correlation_id(bus: ListBus) -> None:
    """get_employee calls list_employees internally — two events, one request."""
    principal = allowed("example_employee:get", "example_employee:read")
    asyncio.run(employee.get_employee(principal, "e2"))

    ids = {e.header.correlation_id for e in bus.published}
    assert len(bus.published) == 2 and len(ids) == 1 and None not in ids


def test_separate_top_level_calls_are_correlated_separately(bus: ListBus) -> None:
    principal = allowed("example_employee:read")
    employee.list_employees(principal)
    employee.list_employees(principal)
    first, second = (e.header.correlation_id for e in bus.published)
    assert first != second


def test_a_body_too_large_to_publish_is_replaced_by_a_marker(bus: ListBus) -> None:
    """Buses bound how many events they hold, not how big; one huge body must not
    become ten thousand in memory. Whoever needs the data reads the record."""
    @requires("example_report:export_test", risk="read")
    def export(principal: Principal) -> dict[str, str]:
        return {"rows": "x" * (emission.MAX_BODY_BYTES + 1)}

    @requires("example_report:small_test", risk="read")
    def small(principal: Principal) -> dict[str, str]:
        return {"rows": "x"}

    export(allowed("example_report:export_test", "example_report:small_test"))
    small(allowed("example_report:export_test", "example_report:small_test"))
    large, fine = bus.published[-2].body, bus.published[-1].body
    assert large["omitted"].startswith("too large") and large["bytes"] > emission.MAX_BODY_BYTES
    assert fine == {"rows": "x"}
