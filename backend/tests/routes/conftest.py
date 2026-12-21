"""Fixtures shared by the route tests. A module defining its own ``admin``
overrides this one — the administration tests need the user id as well."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.events.conftest import wait_until
from tests.fixtures.services import ap
from tests.routes._seat_flow import Script, _subscribe
from tests.routes.test_authz_admin_routes import _grant_via_sql
from tests.routes.test_authz_routes import _make_admin, _register, _sql

Headers = dict[str, str]
AGENT_CAPABILITIES = ("org_agent:create", "org_agent:delegate", "org_agent:revoke",
                      "org_agent:list", "org_agent:read", "org_agent:move",
                      "org_agent:preview_move", "org_agent:retire", "org_agent:set_condition",
                      "org_agent:preauthorize", "org_agent:set_deadline",
                      "org_agent:set_budget", "org_agent:set_compute_policy",
                      "org_agent:read_spend", "org_agent:subscribe",
                      "org_agent:unsubscribe", "org_agent:converse",
                      "org_agent:chat", "org_agent:set_layer",
                      "org_agent:set_description", "org_agent:set_memory", "org_agent:draft_memory",
                      "org_agent:read_briefing",
                      "org_agent:read_activity", "org_agent:list_runs",
                      "org_agent:stop", "org_agent:resume",
                      "org_tenant:stop_agents", "org_tenant:resume_agents",
                      "org_agent:dry_run", "org_agent:list_corrections",
                      "org_agent:withdraw_correction")
INBOX_CAPABILITIES = ("inbox:list", "inbox:read", "inbox:decide", "inbox:message")
PROCESS_CAPABILITIES = ("org_process:read_map", "org_process:read_case",
                        "org_process:read_bottlenecks")


@pytest.fixture
def admin(per_user_client: TestClient, postgres_url: str) -> Headers:
    """The bootstrap administrator: authz_* and org_*, and no seat."""
    _, auth = _register(per_user_client, "admin@example.com")
    _make_admin(postgres_url, "admin@example.com")
    assert wait_until(
        lambda: per_user_client.get("/api/org/chart", headers=auth).status_code == 200)
    return auth


@pytest.fixture
def ap_admin(per_user_client: TestClient, postgres_url: str) -> Headers:
    """The bootstrap administrator, also holding the fixture AP capabilities."""
    uid, auth = _register(per_user_client, "admin@example.com")
    _make_admin(postgres_url, "admin@example.com")
    for key in (*ap.KEYS, *INBOX_CAPABILITIES):  # after authz-grant's registry sync
        _grant_via_sql(postgres_url, uid, key)
    # Their events, as the registry sync would catalogue them for real capabilities.
    _sql(postgres_url,
         "INSERT INTO system_events (id, key, source_function_id) "
         "SELECT gen_random_uuid(), replace(f.key, ':', '.') || '.' || o, f.id "
         "FROM system_functions f CROSS JOIN unnest(ARRAY['succeeded', 'failed']) AS o "
         "WHERE f.key = ANY(%s) ON CONFLICT DO NOTHING", list(ap.KEYS))
    assert wait_until(
        lambda: per_user_client.get("/api/org/chart", headers=auth).status_code == 200)
    return auth


@pytest.fixture
def org(per_user_client: TestClient, ap_admin: Headers) -> dict[str, Any]:
    """Finance Manager (Fiona) over AP Accountant (Alice) and Payroll (Bob), with
    the fixture AP capabilities granted to the AP Accountant's seat."""
    from tests.routes.test_org_chart_routes import (
        ORG_CAPABILITIES,
        _appoint,
        _me,
        _position,
        _seat_group,
    )

    c, admin = per_user_client, ap_admin
    root = _position(c, admin, "Finance Manager")
    seats = {"root": root, "ap": _position(c, admin, "AP Accountant", root),
             "payroll": _position(c, admin, "Payroll", root)}
    groups = {
        "root": _seat_group(c, admin, root, *ORG_CAPABILITIES, *AGENT_CAPABILITIES,
                            "example_invoice:read"),
        "ap": _seat_group(c, admin, seats["ap"], "example_invoice:read", "example_invoice:match",
                          "example_payment_run:prepare", "example_supplier_message:send",
                          "example_payment_run:add_invoice", "example_invoice:ingest",
                          *AGENT_CAPABILITIES),
        "payroll": _seat_group(c, admin, seats["payroll"], "example_invoice:read",
                               *AGENT_CAPABILITIES),
    }
    people = {}
    for name, seat in (("fiona", "root"), ("alice", "ap"), ("bob", "payroll")):
        uid, auth = _register(c, f"{name}@example.com")
        _appoint(c, admin, seats[seat], uid)
        people[name] = auth
    for auth in people.values():
        assert wait_until(lambda a=auth: _me(c, a).json().get("seat_id") is not None)
    return {"seats": seats, "groups": groups, "people": people, "admin": admin}


@pytest.fixture
def inbox_org(per_user_client: TestClient, org: dict[str, Any]) -> dict[str, Any]:
    """Two agent seats under Alice, inbox access for every seat, and releasing a
    payment run added to the AP Accountant's seat."""
    from tests.routes.test_agent_seat_routes import _adapter, _agent, _delegate
    from tests.routes.test_org_chart_routes import _seat_group

    c, admin, alice = per_user_client, org["admin"], org["people"]["alice"]
    for seat in org["seats"].values():
        _seat_group(c, admin, seat, *INBOX_CAPABILITIES)
    c.put(f"/api/admin/groups/{org['groups']['ap']}/capabilities/example_payment_run:release",
          headers=admin)
    c.put(f"/api/admin/groups/{org['groups']['ap']}/capabilities/example_invoice:annotate",
          headers=admin)
    payments = _agent(c, alice, "AP Payment Preparation")
    chasing = _agent(c, alice, "AP Chasing")
    release = f"/api/org/agents/{payments['id']}/delegations/example_payment_run:release"
    assert wait_until(lambda: c.put(release, headers=alice).status_code == 204)
    _delegate(c, alice, payments["id"], "example_payment_run:prepare", "example_invoice:annotate")
    _delegate(c, alice, chasing["id"], "example_supplier_message:send")
    adapter = _adapter(c)
    assert wait_until(lambda: "example_invoice:annotate" in adapter.principal(
        payments["agent_id"]).permissions.capabilities)  # type: ignore[union-attr]
    return {"payments": payments, "chasing": chasing, "adapter": adapter, **org}


@pytest.fixture
def script() -> Iterator[Script]:
    """The scripted seat agents, installed as the runtime's handler."""
    from agent.seats.runtime import install_handler
    from tests.fixtures.services import ap as ap_fixture

    s = Script()
    ap_fixture.INVOICES.clear()
    install_handler(s)
    yield s
    install_handler(None)


@pytest.fixture
def flow(per_user_client: TestClient, inbox_org: dict[str, Any], script: Script,
         monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """AP Intake → AP Matching → AP Payment Preparation, wired by subscriptions."""
    from agent.seats.runtime import SeatRuntime
    from agent.toolkits.adapter import AgentAdapter
    from tests.routes.test_agent_seat_routes import _agent, _delegate
    from tests.routes.test_org_chart_routes import _until

    c, alice = per_user_client, inbox_org["people"]["alice"]
    intake, matching = _agent(c, alice, "AP Intake"), _agent(c, alice, "AP Matching")
    payments = inbox_org["payments"]
    _delegate(c, alice, intake["id"], "example_invoice:ingest")
    _delegate(c, alice, matching["id"], "example_invoice:read", "example_invoice:match")
    _delegate(c, alice, payments["id"], "example_invoice:read", "example_payment_run:add_invoice")
    script.titles = {intake["id"]: "AP Intake", matching["id"]: "AP Matching",
                     payments["id"]: "AP Payment Preparation"}
    adapter: AgentAdapter = inbox_org["adapter"]
    _until(lambda: "example_invoice:read" in adapter.principal(payments["agent_id"])
           .permissions.capabilities)  # type: ignore[union-attr]
    assert _subscribe(c, alice, matching["id"], "example_invoice.ingest.succeeded").status_code == 201
    assert _subscribe(c, alice, payments["id"], "example_invoice.match.succeeded").status_code == 201
    runtime: SeatRuntime = c.app.state.seat_runtime  # type: ignore[attr-defined]
    # The fixture's tools are not registered with the project; run the agents
    # through the adapter that offers them, as every other test does.
    monkeypatch.setattr(runtime, "_adapter", adapter)
    runtime.routes.reload()
    return {**inbox_org, "intake": intake, "matching": matching, "runtime": runtime,
            "adapter": adapter}
