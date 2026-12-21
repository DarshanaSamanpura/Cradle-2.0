"""Agent seats, delegation and the tool adapter — end to end.

Real app, database, triggers and permission cache, with the fixture AP domain
(VIRTUAL-EMPLOYEES.md §8) standing in for a project's capabilities. The agent
is driven directly through the adapter: no model runs, but every call takes the
path a model's tool call would.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.services import agent_seats
from agent.services.errors import Refused
from agent.toolkits.adapter import PLATFORM_TOOLS, AgentAdapter, AgentUnavailable
from tests.fixtures.services import ap
from tests.routes.conftest import AGENT_CAPABILITIES
from tests.routes.test_authz_routes import _register, _sql
from tests.routes.test_org_chart_routes import _appoint, _caps, _me, _until

Headers = dict[str, str]


@pytest.fixture
def admin(ap_admin: Headers) -> Headers:
    """In this module the administrator always holds the fixture AP capabilities."""
    return ap_admin


def _agent(c: TestClient, auth: Headers, title: str, reports_to: str | None = None) -> Any:
    response = c.post("/api/org/agents", json={"title": title, "reports_to": reports_to},
                      headers=auth)
    assert response.status_code == 201, response.text
    return response.json()


def _delegate(c: TestClient, auth: Headers, seat: str, *keys: str) -> None:
    for key in keys:
        response = c.put(f"/api/org/agents/{seat}/delegations/{key}", headers=auth)
        assert response.status_code == 204, response.text


def _adapter(c: TestClient) -> AgentAdapter:
    return AgentAdapter(c.app.state.principals, tools=ap.TOOLS)  # type: ignore[attr-defined]


def _can(adapter: AgentAdapter, agent_id: str, tool: str, **args: Any) -> bool:
    return adapter.call(adapter.principal(agent_id), tool, args).ok


# ── The AP chart of §8 ──────────────────────────────────────────────


def test_the_ap_accountant_staffs_their_team_with_agents(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    intake = _agent(c, alice, "AP Intake")
    matching = _agent(c, alice, "AP Matching")
    payments = _agent(c, alice, "AP Payment Preparation")
    _delegate(c, alice, intake["id"], "example_invoice:read")
    _delegate(c, alice, matching["id"], "example_invoice:read", "example_invoice:match")
    _delegate(c, alice, payments["id"], "example_payment_run:prepare")

    adapter = _adapter(c)
    _until(lambda: _can(adapter, matching["agent_id"], "match_invoice",
                        invoice_id="4471", purchase_order="PO-9"))
    assert not _can(adapter, matching["agent_id"], "prepare_payment_run", total=100)
    assert _can(adapter, payments["agent_id"], "prepare_payment_run", total=100)
    assert {t.name for t in adapter.tools(adapter.principal(matching["agent_id"]))} == {
        "read_invoice", "match_invoice", *(t.name for t in PLATFORM_TOOLS)}  # every agent's

    chart = {p["title"]: p for p in c.get("/api/org/chart", headers=org["admin"]).json()}
    assert chart["AP Matching"]["seat_type"] == "agent"
    assert chart["AP Matching"]["reports_to"] == org["seats"]["ap"]
    assert [h["kind"] for h in chart["AP Matching"]["holders"]] == ["agent"]
    listed = {s["title"] for s in c.get("/api/org/agents", headers=alice).json()["items"]}
    assert listed == {"AP Intake", "AP Matching", "AP Payment Preparation"}


def test_an_agent_acts_on_its_seats_authority(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Matching")
    _delegate(c, alice, seat["id"], "example_invoice:read")
    adapter = _adapter(c)
    _until(lambda: _can(adapter, seat["agent_id"], "read_invoice", invoice_id="1"))
    me = adapter.principal(seat["agent_id"])
    assert (me.kind, me.seat_id, me.acts_for) == ("agent", seat["id"], seat["id"])


# ── Delegation only narrows ─────────────────────────────────────────


def test_only_what_the_seat_above_holds_can_be_delegated(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Payment Preparation")
    response = c.put(f"/api/org/agents/{seat['id']}/delegations/example_payment_run:release",
                     headers=alice)
    assert response.status_code == 403
    assert "does not hold" in response.json()["detail"]
    assert c.put(f"/api/org/agents/{seat['id']}/delegations/no_such:thing",
                 headers=alice).status_code == 404


def test_the_parent_losing_a_capability_takes_it_from_its_agents_on_the_next_call(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    """Through the permission cache: the trigger cascades from the seat to the
    agent seats beneath it, so nothing stale survives the revocation."""
    c, alice, admin = per_user_client, org["people"]["alice"], org["admin"]
    seat = _agent(c, alice, "AP Matching")
    _delegate(c, alice, seat["id"], "example_invoice:read", "example_invoice:match")
    adapter = _adapter(c)
    _until(lambda: _can(adapter, seat["agent_id"], "read_invoice", invoice_id="1"))
    assert c.app.state.principals.enabled  # type: ignore[attr-defined] — the cache is in play

    assert c.delete(f"/api/admin/groups/{org['groups']['ap']}/capabilities/example_invoice:read",
                    headers=admin).status_code == 204
    _until(lambda: not _can(adapter, seat["agent_id"], "read_invoice", invoice_id="1"))
    assert _can(adapter, seat["agent_id"], "match_invoice", invoice_id="1",
                purchase_order="PO")
    detail = c.get(f"/api/org/agents/{seat['id']}", headers=alice).json()
    assert "example_invoice:read" in detail["delegated"] and "example_invoice:read" not in detail["effective"]


def test_revoking_a_delegation(per_user_client: TestClient, org: dict[str, Any]) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Intake")
    _delegate(c, alice, seat["id"], "example_invoice:read")
    adapter = _adapter(c)
    _until(lambda: _can(adapter, seat["agent_id"], "read_invoice", invoice_id="1"))
    assert c.delete(f"/api/org/agents/{seat['id']}/delegations/example_invoice:read",
                    headers=alice).status_code == 204
    _until(lambda: not _can(adapter, seat["agent_id"], "read_invoice", invoice_id="1"))
    assert c.delete(f"/api/org/agents/{seat['id']}/delegations/example_invoice:read",
                    headers=alice).status_code == 404


def test_the_agent_seats_own_restrictions_narrow_further(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Intake")
    _delegate(c, alice, seat["id"], "example_invoice:read")
    _sql(postgres_url,
         "INSERT INTO data_restrictions (id, scope, target_id, resource, denied_columns, "
         "row_predicate) VALUES (%s, 'principal', %s, 'example_invoice', '[\"bank_account\"]', "
         "'{\"field\": \"home\", \"op\": \"eq\", \"value\": \"Kandy\"}')",
         uuid.uuid4(), uuid.UUID(seat["id"]))
    adapter = _adapter(c)

    def narrowed() -> bool:
        p = adapter.principal(seat["agent_id"]).permissions
        return p is not None and p.denied_for("example_invoice") == {"bank_account"} and (
            p.filter_for("example_invoice") is not None)

    _until(narrowed)


# ── Who manages an agent seat ───────────────────────────────────────


def test_only_its_managers_change_an_agent_seat(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c = per_user_client
    seat = _agent(c, org["people"]["alice"], "AP Intake")
    bob, fiona = org["people"]["bob"], org["people"]["fiona"]
    assert c.put(f"/api/org/agents/{seat['id']}/delegations/example_invoice:read",
                 headers=bob).status_code == 403
    assert c.get(f"/api/org/agents/{seat['id']}", headers=bob).status_code == 403
    _delegate(c, fiona, seat["id"], "example_invoice:read")  # the seat above Alice manages it too


@pytest.mark.parametrize("attempt", ["agent beneath an agent", "position beneath an agent",
                                     "person appointed to an agent seat",
                                     "agent beside my seat"])
def test_agent_seats_stay_leaves_under_human_seats(
    per_user_client: TestClient, org: dict[str, Any], attempt: str,
) -> None:
    c, alice, admin = per_user_client, org["people"]["alice"], org["admin"]
    seat = _agent(c, alice, "AP Intake")
    carol, _ = _register(c, "carol@example.com")
    response = {
        "agent beneath an agent": lambda: c.post(
            "/api/org/agents", json={"title": "x", "reports_to": seat["id"]}, headers=alice),
        "position beneath an agent": lambda: c.post(
            "/api/org/positions", json={"title": "x", "reports_to": seat["id"]},
            headers=admin),
        "person appointed to an agent seat": lambda: _appoint(c, admin, seat["id"], carol),
        "agent beside my seat": lambda: c.post(
            "/api/org/agents", json={"title": "x", "reports_to": org["seats"]["payroll"]},
            headers=alice),
    }[attempt]()
    assert response.status_code == 403, response.text


def test_agents_cannot_create_agents(per_user_client: TestClient, org: dict[str, Any]) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Intake")
    _delegate(c, alice, seat["id"], "org_agent:create")
    adapter = _adapter(c)
    _until(lambda: adapter.principal(seat["agent_id"]).permissions.allows(  # type: ignore[union-attr]
        "org_agent:create"))
    with pytest.raises(Refused, match="only a human"):
        agent_seats.create_agent_seat(adapter.principal(seat["agent_id"]), "Helper")


# ── Moving and retiring ─────────────────────────────────────────────


def test_moving_an_agent_seat_shows_and_then_prunes_what_it_loses(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, alice, fiona = per_user_client, org["people"]["alice"], org["people"]["fiona"]
    seat = _agent(c, alice, "AP Matching")
    _delegate(c, alice, seat["id"], "example_invoice:read", "example_invoice:match")
    to_payroll = {"reports_to": org["seats"]["payroll"]}

    preview = c.get(f"/api/org/agents/{seat['id']}/move-preview", params=to_payroll,
                    headers=fiona).json()
    assert preview["would_lose"] == ["example_invoice:match"]
    assert c.post(f"/api/org/agents/{seat['id']}/move", json=to_payroll,
                  headers=alice).status_code == 403  # outside Alice's part of the chart
    moved = c.post(f"/api/org/agents/{seat['id']}/move", json=to_payroll, headers=fiona).json()
    assert moved["lost"] == ["example_invoice:match"]

    detail = c.get(f"/api/org/agents/{seat['id']}", headers=fiona).json()
    assert detail["delegated"] == ["example_invoice:read"] and detail["reports_to"] == to_payroll[
        "reports_to"]
    assert seat["id"] in {s["id"] for s in c.get("/api/org/agents",
                                                  headers=org["people"]["bob"]).json()["items"]}
    lines = _sql(postgres_url, "SELECT reports_to, until FROM position_reporting "
                               "WHERE position_id = %s ORDER BY since", uuid.UUID(seat["id"]))
    assert [(str(r["reports_to"]), r["until"] is None) for r in lines] == [
        (org["seats"]["ap"], False), (org["seats"]["payroll"], True)]


def test_a_retired_agent_seat_cannot_act(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice = per_user_client, org["people"]["alice"]
    seat = _agent(c, alice, "AP Intake")
    _delegate(c, alice, seat["id"], "example_invoice:read")
    adapter = _adapter(c)
    _until(lambda: _can(adapter, seat["agent_id"], "read_invoice", invoice_id="1"))
    assert c.delete(f"/api/org/agents/{seat['id']}", headers=alice).status_code == 204

    def unavailable() -> bool:
        try:
            adapter.principal(seat["agent_id"])
        except AgentUnavailable:
            return True
        return False

    _until(unavailable)


# ── A deployment with no chart: the implicit seat ───────────────────


@pytest.fixture
def solo(per_user_client: TestClient, admin: Headers) -> tuple[str, Headers, str]:
    """Dana holds no seat; her own group lets her run her own Buddies."""
    c = per_user_client
    uid, auth = _register(c, "dana@example.com")
    gid = c.post("/api/admin/groups", json={"name": "buddy-owners"}, headers=admin).json()["id"]
    for key in (*AGENT_CAPABILITIES, "example_invoice:read"):
        c.put(f"/api/admin/groups/{gid}/capabilities/{key}", headers=admin)
    c.put(f"/api/admin/groups/{gid}/members/{uid}", headers=admin)
    _until(lambda: "org_agent:create" in _caps(c, auth))
    return uid, auth, gid


def test_a_person_with_no_seat_owns_their_buddy_through_an_implicit_seat(
    per_user_client: TestClient, admin: Headers, solo: tuple[str, Headers, str],
) -> None:
    c = per_user_client
    _, dana, gid = solo
    buddy = _agent(c, dana, "Dana's Buddy")
    _delegate(c, dana, buddy["id"], "example_invoice:read")
    adapter = _adapter(c)
    _until(lambda: _can(adapter, buddy["agent_id"], "read_invoice", invoice_id="1"))

    assert _me(c, dana).json()["seat_id"] is None
    assert c.get("/api/me/seats", headers=dana).json()["seats"] == []
    titles = {p["title"] for p in c.get("/api/org/chart", headers=admin).json()}
    assert "Personal seat" not in titles
    assert [s["title"] for s in c.get("/api/org/agents", headers=dana).json()["items"]] == [
        "Dana's Buddy"]
    assert c.post("/api/org/agents", json={"title": "x", "reports_to": buddy["reports_to"]},
                  headers=dana).status_code == 403

    # Dana's own groups are the implicit seat's authority: losing one cascades.
    c.delete(f"/api/admin/groups/{gid}/capabilities/example_invoice:read", headers=admin)
    _until(lambda: not _can(adapter, buddy["agent_id"], "read_invoice", invoice_id="1"))


def test_nobody_else_manages_a_persons_buddy(
    per_user_client: TestClient, solo: tuple[str, Headers, str], org: dict[str, Any],
) -> None:
    c = per_user_client
    buddy = _agent(c, solo[1], "Dana's Buddy")
    for auth in org["people"].values():
        assert c.get(f"/api/org/agents/{buddy['id']}", headers=auth).status_code == 403


# ── The adapter's own guards ────────────────────────────────────────


def test_the_adapter_refuses_what_is_not_an_acting_agent(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c = per_user_client
    adapter = _adapter(c)
    alice_id = _me(c, org["people"]["alice"]).json()["principal_id"]
    for who in (alice_id, str(uuid.uuid4())):
        with pytest.raises(AgentUnavailable):
            adapter.principal(who)

    seat = _agent(c, org["people"]["alice"], "AP Intake")
    _delegate(c, org["people"]["alice"], seat["id"], "example_invoice:read")
    _until(lambda: _can(adapter, seat["agent_id"], "read_invoice", invoice_id="1"))
    me = adapter.principal(seat["agent_id"])
    smuggled = adapter.call(me, "read_invoice", {"invoice_id": "1", "principal": alice_id})
    assert (smuggled.ok, smuggled.error) == (False, "invalid")
