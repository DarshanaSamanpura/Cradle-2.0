"""Tests for agent/authz/capabilities.py."""

from __future__ import annotations

import asyncio
import importlib
from collections.abc import Iterator
from typing import Any

import pytest

from agent.authz import (
    NotPermitted,
    Permissions,
    Principal,
    capability_of,
    declarations,
    requires,
)
from agent.authz import capabilities as capabilities_mod


def allowed(*keys: str) -> Principal:
    """A principal already carrying resolved permissions, as an adapter builds it."""
    return Principal(id="u1", kind="human").with_permissions(
        Permissions(capabilities=frozenset(keys))
    )


ALICE = allowed(
    "example_employee:read", "example_employee:update", "example_employee:get", "example_employee:archive", "example_employee:sync"
)


@pytest.fixture(autouse=True)
def _isolate_declarations() -> Iterator[None]:
    """Run each test against an empty registry, restoring it afterwards.

    Declaring a capability is an import-time side effect, so without this a test
    that registers `x:y` leaks it into every later test. Starting empty matters
    as much as restoring: these tests declare `example_employee:*` keys of their own,
    which would collide with the fixture domain whenever another test module
    happened to import it first — a failure that depended on collection order.
    """
    saved = dict(capabilities_mod._DECLARATIONS)
    capabilities_mod._DECLARATIONS.clear()
    yield
    capabilities_mod._DECLARATIONS.clear()
    capabilities_mod._DECLARATIONS.update(saved)


# ── Key validation ──────────────────────────────────────────────────


def test_valid_key_accepted() -> None:
    @requires("example_employee:read")
    def f(principal: Principal) -> None: ...

    assert capability_of(f) is not None


@pytest.mark.parametrize(
    "key",
    ["example_employee", "Employee:read", "employee:Read", "1employee:read", "employee read",
     "employee:", ":read", "employee::read", "example_employee:read:extra"],
)
def test_malformed_keys_rejected(key: str) -> None:
    """The key is the capability's identity — what a group grants and what the
    registry keys on — so a typo is an unreachable permission, not a cosmetic
    problem. Rejected at decoration time, which is import time."""
    with pytest.raises(ValueError, match="capability key"):

        @requires(key)
        def f(principal: Principal) -> None: ...


# ── Signature enforcement ───────────────────────────────────────────


def test_first_parameter_must_be_principal() -> None:
    with pytest.raises(TypeError, match="expected 'principal'"):

        @requires("example_employee:read")
        def f(employee_id: str) -> None: ...


def test_function_with_no_parameters_rejected() -> None:
    with pytest.raises(TypeError, match="takes no arguments"):

        @requires("example_employee:read")
        def f() -> None: ...


def test_keyword_only_principal_rejected() -> None:
    """Positional, so that calling without deciding who is calling is a
    TypeError rather than a default quietly applying."""
    with pytest.raises(TypeError, match="must be positional"):

        @requires("example_employee:read")
        def f(*, principal: Principal) -> None: ...


def test_calling_without_a_principal_is_a_type_error() -> None:
    @requires("example_employee:read")
    def f(principal: Principal, employee_id: str) -> str:
        return employee_id

    with pytest.raises(TypeError):
        f(employee_id="e1")  # type: ignore[call-arg]


# ── Enforcement ─────────────────────────────────────────────────────


def test_a_principal_without_the_capability_is_denied() -> None:
    @requires("example_employee:archive")
    def f(principal: Principal) -> str:
        return "ran"

    with pytest.raises(NotPermitted, match="example_employee:archive"):
        f(allowed("example_employee:read"))


def test_an_unresolved_principal_is_denied() -> None:
    """Permissions are resolved once per request at the adapter. A principal that
    never went through one has None, and the decision denies rather than
    resolving lazily — the alternative hides both the cost and the omission."""

    @requires("example_employee:read")
    def f(principal: Principal) -> str:
        return "ran"

    with pytest.raises(NotPermitted):
        f(Principal(id="u1", kind="human"))


def test_denial_happens_before_the_body_runs() -> None:
    """Not merely that it raises — that nothing happened first."""
    ran = []

    @requires("example_employee:archive")
    def f(principal: Principal) -> None:
        ran.append(True)

    with pytest.raises(NotPermitted):
        f(allowed("example_employee:read"))
    assert ran == []


def test_async_denial_also_happens_before_the_body() -> None:
    ran = []

    @requires("example_employee:archive")
    async def f(principal: Principal) -> None:
        ran.append(True)

    with pytest.raises(NotPermitted):
        asyncio.run(f(allowed("example_employee:read")))
    assert ran == []


# ── Duplicate keys ──────────────────────────────────────────────────


def test_two_functions_cannot_share_a_key() -> None:
    """Two capabilities sharing an identity would make a grant ambiguous about
    what it actually permits."""

    @requires("example_employee:read")
    def first(principal: Principal) -> None: ...

    with pytest.raises(ValueError, match="declared twice"):

        @requires("example_employee:read")
        def second(principal: Principal) -> None: ...


def test_redeclaring_the_same_function_is_allowed() -> None:
    """A module imported twice under different names must not fail — the
    declaration is idempotent for the same qualified name."""

    def f(principal: Principal) -> None: ...

    requires("example_employee:read")(f)
    requires("example_employee:read")(f)


# ── The wrapper ─────────────────────────────────────────────────────


def test_sync_call_passes_through_arguments_and_result() -> None:
    @requires("example_employee:update")
    def f(principal: Principal, employee_id: str, *, department: str) -> dict[str, Any]:
        return {"id": employee_id, "department": department, "by": principal.id}

    assert f(ALICE, "e1", department="finance") == {
        "id": "e1", "department": "finance", "by": "u1",
    }


def test_async_call_passes_through() -> None:
    @requires("example_employee:get")
    async def f(principal: Principal, employee_id: str) -> str:
        return f"{principal.id}:{employee_id}"

    assert asyncio.run(f(ALICE, "e1")) == "u1:e1"


def test_exceptions_propagate() -> None:
    @requires("example_employee:archive")
    def f(principal: Principal) -> None:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        f(ALICE)


def test_wrapper_preserves_identity() -> None:
    """functools.wraps, so tracebacks, docs and introspection still point at the
    real function rather than at the decorator."""

    @requires("example_employee:read")
    def list_employees(principal: Principal) -> None:
        """Real docstring."""

    assert list_employees.__name__ == "list_employees"
    assert list_employees.__doc__ == "Real docstring."


# ── The declaration registry ────────────────────────────────────────


def test_risk_defaults_to_unclassified() -> None:
    """Unclassified means most-restrictive, not unrestricted: closed to agents
    until someone classifies it deliberately."""

    @requires("example_employee:sync")
    def f(principal: Principal) -> None: ...

    assert capability_of(f).risk is None  # type: ignore[union-attr]


def test_risk_is_recorded_when_declared() -> None:
    @requires("example_employee:archive", risk="irreversible")
    def f(principal: Principal) -> None: ...

    assert capability_of(f).risk == "irreversible"  # type: ignore[union-attr]


def test_declaration_records_where_the_capability_lives() -> None:
    @requires("example_employee:read")
    def f(principal: Principal) -> None: ...

    spec = capability_of(f)
    assert spec is not None
    assert spec.module == __name__
    assert "f" in spec.function


def test_declarations_returns_a_copy() -> None:
    """Callers must not be able to edit the registry by mutating what they read."""

    @requires("example_employee:read")
    def f(principal: Principal) -> None: ...

    snapshot = declarations()
    assert "example_employee:read" in snapshot
    snapshot["injected:key"] = snapshot["example_employee:read"]
    assert "injected:key" not in declarations()


def test_capability_of_undecorated_function_is_none() -> None:
    def plain(principal: Principal) -> None: ...

    assert capability_of(plain) is None


# ── The fixture domain ──────────────────────────────────────────────


def test_fixture_domain_registers_its_capabilities() -> None:
    """Cradle ships no business domain, so the framework is exercised against a
    fixture one. Importing it must populate the registry.

    Reloaded rather than imported: another test module may have imported it
    already, and a second import is a no-op that would declare nothing."""
    from tests.fixtures.services.employee import commands, queries

    importlib.reload(queries)
    importlib.reload(commands)

    keys = declarations()
    for key in ("example_employee:read", "example_employee:get", "example_employee:update",
                "example_employee:archive", "example_employee:sync_directory"):
        assert key in keys, f"{key} was not declared"
    assert keys["example_employee:read"].risk == "read"
    assert keys["example_employee:archive"].risk == "irreversible"
    assert keys["example_employee:sync_directory"].risk is None


# ── Ledger declarations ─────────────────────────────────────────────


def test_a_ledger_records_the_metric_and_the_argument_it_counts() -> None:
    @requires("example_run:prepare", risk="write", ledger={"prepared_total": "total"})
    def prepare(principal: Principal, total: float, note: str = "") -> None: ...

    spec = capability_of(prepare)
    assert spec is not None
    assert (spec.ledger, spec.params) == ({"prepared_total": "total"}, ("total", "note"))


@pytest.mark.parametrize(("ledger", "error"), [
    ({"Prepared-Total": "total"}, ValueError),
    ({"prepared_total": "amount"}, TypeError),
])
def test_a_bad_ledger_fails_at_import(ledger: dict[str, str], error: type[Exception]) -> None:
    with pytest.raises(error):
        @requires("example_run:prepare", risk="write", ledger=ledger)
        def prepare(principal: Principal, total: float) -> None: ...


def test_a_human_with_no_limits_never_touches_the_ledger() -> None:
    """Nothing to check and nothing to count, so no transaction is opened — this
    runs with no database at all."""
    @requires("example_run:prepare", risk="write", ledger={"prepared_total": "total"})
    def prepare(principal: Principal, total: float) -> float:
        return total

    assert prepare(allowed("example_run:prepare"), 5.0) == 5.0


def test_a_ledger_can_count_calls_with_a_constant() -> None:
    @requires("example_mail:send", risk="external", ledger={"messages_sent": 1})
    def send(principal: Principal, to: str) -> None: ...

    spec = capability_of(send)
    assert spec is not None and spec.ledger == {"messages_sent": 1}


@pytest.mark.parametrize("amount", [0, -1, True, None])
def test_a_constant_ledger_amount_is_positive(amount: Any) -> None:
    with pytest.raises(ValueError, match="positive number"):
        @requires("example_mail:send", risk="external", ledger={"messages_sent": amount})
        def send(principal: Principal, to: str) -> None: ...


def test_related_cases_are_declared_against_real_parameters() -> None:
    @requires("example_run:add", risk="write", entity="run_id", related={"example_invoice": "invoice_ids"})
    def add(principal: Principal, run_id: str, invoice_ids: list[str]) -> None: ...

    spec = capability_of(add)
    assert spec is not None and spec.related == {"example_invoice": "invoice_ids"}
    with pytest.raises(TypeError, match="not one of its parameters"):
        @requires("example_run:add2", risk="write", related={"example_invoice": "nope"})
        def add2(principal: Principal, run_id: str) -> None: ...
    with pytest.raises(ValueError, match="snake_case"):
        @requires("example_run:add3", risk="write", related={"Invoice": "run_id"})
        def add3(principal: Principal, run_id: str) -> None: ...
