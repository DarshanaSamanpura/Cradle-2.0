"""The Screen Assistant reads for the person asking, never with more than they may see
(CRADLE-DECISIONS.md #104): its capabilities are its declared forms' reads, intersected
with the person's — capabilities, rows and columns — at the gate, and the audit names
the person. Real app, database and permission cache.

Alice (AP Accountant) is the "Colombo advisor": her seat sees only Colombo's stock and
not its cost. Fiona (Finance Manager, the System Administrator) is the "CEO": both."""

# ruff: noqa: F811 — the fixtures imported below are the test arguments

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz import Principal
from agent.authz.cache import PermissionCache
from agent.runtime.chat_handler import screen_principal
from agent.runtime.seat_context import ScreenContext
from agent.screens import forms
from agent.screens.access import NOTHING
from agent.screens.forms import Form
from tests.events.conftest import wait_until
from tests.fixtures.forms import declare
from tests.fixtures.services import ap
from tests.routes.test_agent_seat_routes import _adapter
from tests.routes.test_authz_routes import _sql
from tests.routes.test_screen_assistant import configured, screen  # noqa: F401

STOCK_FORM = Form(id="example_stock_price", title="Price a part", tools=("list_stock",),
                  fields=("part", "price"), opens_with="example_stock:list")


@pytest.fixture
def stock(per_user_client: TestClient, screen: dict[str, Any], postgres_url: str,
          monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The stock list granted to the Finance Manager and the AP Accountant; the AP
    Accountant's seat restricted to Colombo, without the cost."""
    c, admin = per_user_client, screen["admin"]
    monkeypatch.setattr("agent.tools.TOOLS", ap.TOOLS)
    declare(monkeypatch, STOCK_FORM)
    for group in ("root", "ap"):
        granted = c.put(f"/api/admin/groups/{screen['groups'][group]}/capabilities/"
                        "example_stock:list", headers=admin)
        assert granted.status_code == 204, granted.text
    _sql(postgres_url,
         "INSERT INTO data_restrictions (id, scope, target_id, resource, denied_columns, "
         "row_predicate) VALUES (%s, 'principal', %s, 'example_stock', '[\"cost\"]', "
         "'{\"field\": \"garage\", \"op\": \"eq\", \"value\": \"colombo\"}')",
         uuid.uuid4(), uuid.UUID(screen["seats"]["ap"]))
    return screen


def _person(c: TestClient, url: str, email: str) -> Principal:
    """A person as a request resolves them: in their seat, with its permissions."""
    cache: PermissionCache = c.app.state.principals  # type: ignore[attr-defined]
    uid = str(_sql(url, "SELECT id::text AS id FROM users WHERE email = %s", email)[0]["id"])
    stored = cache.principal(uid)
    assert stored is not None
    caller = stored.in_seat(next(iter(cache.holdings(uid))))
    return caller.with_permissions(cache.resolve(caller))


def _stock_for(c: TestClient, url: str, data: dict[str, Any], email: str) -> Any:
    adapter = _adapter(c)
    acting = screen_principal(adapter.principal(data["agent"]), _person(c, url, email))
    return adapter.call(acting, "list_stock", {})


def test_a_colombo_advisor_gets_colombo_stock_only_and_never_its_cost(
    per_user_client: TestClient, stock: dict[str, Any], postgres_url: str,
) -> None:
    c = per_user_client
    assert wait_until(lambda: _stock_for(c, postgres_url, stock, "alice@example.com").ok)
    told = _stock_for(c, postgres_url, stock, "alice@example.com")
    assert told.result == [{"part": "BRK-22", "garage": "colombo", "price": 120}]


def test_the_system_administrator_sees_both_garages(
    per_user_client: TestClient, stock: dict[str, Any], postgres_url: str,
) -> None:
    c = per_user_client
    assert wait_until(lambda: _stock_for(c, postgres_url, stock, "fiona@example.com").ok)
    told = _stock_for(c, postgres_url, stock, "fiona@example.com")
    assert [r["garage"] for r in told.result] == ["colombo", "jaffna"]
    assert all("cost" in r for r in told.result)


def test_a_person_without_the_read_gets_nothing_and_nobody_asking_gets_nothing(
    per_user_client: TestClient, stock: dict[str, Any], postgres_url: str,
) -> None:
    c = per_user_client
    adapter = _adapter(c)
    bob = _stock_for(c, postgres_url, stock, "bob@example.com")  # Payroll holds no stock read
    assert not bob.ok
    alone = adapter.call(adapter.principal(stock["agent"]), "list_stock", {})
    assert not alone.ok  # the gate refuses it acting for nobody


def test_it_is_told_what_each_person_may_not_see(
    per_user_client: TestClient, stock: dict[str, Any], postgres_url: str,
) -> None:
    c = per_user_client
    adapter = _adapter(c)

    def told(email: str) -> str:
        acting = screen_principal(adapter.principal(stock["agent"]),
                                  _person(c, postgres_url, email))
        context = ScreenContext(lambda: acting, forms.all_tools, STOCK_FORM.tools)
        return context()["access"]

    assert wait_until(lambda: "garage is colombo" in told("alice@example.com"))
    assert "cost is hidden from them" in told("alice@example.com")
    assert told("fiona@example.com") == NOTHING
    assert "not available to this person" in told("bob@example.com")


def test_the_system_administrator_gains_nothing_and_the_audit_names_the_person(
    per_user_client: TestClient, stock: dict[str, Any], postgres_url: str,
) -> None:
    c = per_user_client
    fiona = _person(c, postgres_url, "fiona@example.com")
    assert fiona.permissions is not None
    assert not fiona.permissions.allows("example_purchase_order:read")
    assert wait_until(lambda: _stock_for(c, postgres_url, stock, "alice@example.com").ok)
    alice = _person(c, postgres_url, "alice@example.com").id

    def recorded() -> list[dict[str, Any]]:
        return _sql(postgres_url, "SELECT actor_kind, on_behalf_of FROM audit_log "
                                  "WHERE capability = 'example_stock:list' "
                                  "AND outcome = 'succeeded'")

    assert wait_until(lambda: any(r["on_behalf_of"] == alice for r in recorded()))
    assert {r["actor_kind"] for r in recorded()} == {"agent"}
