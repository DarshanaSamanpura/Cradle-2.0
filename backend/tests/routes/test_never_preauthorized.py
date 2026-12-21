"""Capabilities that always ask a person — ``@requires(..., preauthorizable=False)``
(CRADLE-DECISIONS.md #54, the pilot's F8)."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz import Principal, capabilities, requires
from agent.services.authz_admin._catalog import declaration_of
from agent.services.process import map as process_map
from scripts import register_functions
from tests.routes.test_inbox import _call
from tests.routes.test_org_chart_routes import _until
from tests.routes.test_setup_assistant import (
    Scripted,
    _proposal,
    assistant,  # noqa: F401 — a fixture, used by name below
)

KEY = "example_supplier_message:send"


def _declare_never(value: bool) -> None:
    """Flip the declaration the gate itself holds — as a project changing its
    ``@requires`` and restarting would. The spec is frozen, hence the setattr."""
    object.__setattr__(capabilities._DECLARATIONS[KEY], "preauthorizable", value)


@pytest.fixture
def always_asks() -> Iterator[None]:
    """The fixture's external capability, declared as never pre-authorizable."""
    _declare_never(False)
    yield
    _declare_never(True)


def _url(seat: dict[str, Any]) -> str:
    return f"/api/org/agents/{seat['id']}/delegations/{KEY}/preauthorized"


def test_no_manager_may_pre_authorize_it(per_user_client: TestClient,
                                         inbox_org: dict[str, Any], always_asks: None) -> None:
    c, alice, chasing = per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]
    refused = c.put(_url(chasing), json={"preauthorized": True}, headers=alice)
    assert refused.status_code == 403 and "always asks a person" in refused.text
    assert c.put(_url(chasing), json={"preauthorized": False}, headers=alice).status_code == 200


def test_a_pre_authorization_made_earlier_no_longer_skips_the_person(
        per_user_client: TestClient, inbox_org: dict[str, Any]) -> None:
    c, alice, chasing = per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]
    adapter = inbox_org["adapter"]
    assert c.put(_url(chasing), json={"preauthorized": True}, headers=alice).status_code == 200
    _until(lambda: _call(adapter, chasing, "send_supplier_message", supplier="a", text="x").ok)

    _declare_never(False)  # the project then declares it never pre-authorizable
    try:
        asked = _call(adapter, chasing, "send_supplier_message", supplier="a", text="x")
        assert asked.error == "sent_to_owner"
    finally:
        _declare_never(True)


def test_the_setup_assistant_never_offers_it(per_user_client: TestClient,
                                             inbox_org: dict[str, Any], assistant: Scripted,  # noqa: F811
                                             always_asks: None) -> None:
    body = _proposal(per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]["id"],
                     assistant, {"kind": "ask_first", "capability": KEY, "ask": False})
    assert body["proposal"] is None and "always asks a person first" in body["text"]
    kept = _proposal(per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]["id"],
                     assistant, {"kind": "ask_first", "capability": KEY, "ask": True})
    assert kept["proposal"] == {"kind": "ask_first", "capability": KEY, "ask": True}


class _Rows:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def execute(self, *_args: Any) -> None: ...

    def fetchall(self) -> list[dict[str, Any]]:
        return self._rows


def test_the_process_map_shows_a_person_confirming(always_asks: None) -> None:
    row = {"id": "seat", "reports_to": "boss", "key": KEY, "risk_class": "external",
           "condition_description": None, "preauthorized": True}
    edges = process_map._agent_edges(_Rows([row]), [])
    assert any(e["kind"] == "confirm" and e["capability"] == KEY for e in edges)


def test_the_capability_detail_reports_the_flag() -> None:
    declared = declaration_of("authz_group:create")
    assert declared is not None and declared["preauthorizable"] is True


def test_only_an_external_capability_can_say_so() -> None:
    with pytest.raises(ValueError, match="only to risk='external'"):
        @requires("example_nothing_here:write", risk="write", preauthorizable=False)
        def write(principal: Principal) -> None: ...

    @requires("example_nothing_here:send", risk="external", preauthorizable=False)
    def send(principal: Principal) -> None: ...

    try:
        assert capabilities.declarations()["example_nothing_here:send"].preauthorizable is False
    finally:
        capabilities._DECLARATIONS.pop("example_nothing_here:send", None)


def _declared(source: str) -> dict[str, Any]:
    call = ast.parse(source).body[0].decorator_list[0]  # type: ignore[attr-defined]
    return register_functions._declaration(call, "m.f")


def test_the_registry_reads_it_from_the_source() -> None:
    assert _declared('@requires("a:b", risk="external", preauthorizable=False)\ndef f(): ...'
                     ) == {"risk_class": "external", "preauthorizable": False, "outside": True}
    with pytest.raises(register_functions.RegistryError, match="True or False"):
        _declared('@requires("a:b", risk="external", preauthorizable=NO)\ndef f(): ...')
