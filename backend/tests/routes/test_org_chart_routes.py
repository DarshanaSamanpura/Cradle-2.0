"""The organization chart and seats over HTTP — end to end.

Real app, real database, real triggers and cache (VIRTUAL-EMPLOYEES.md §2–§3).
Holdings and grants reach the cache through a notification a few milliseconds
after they commit, so checks that depend on one wait for it.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _make_admin, _register, _sql

Headers = dict[str, str]
ORG_CAPABILITIES = ("org_chart:read", "org_position:create", "org_position:rename",
                    "org_position:move", "org_position:retire", "org_holder:appoint",
                    "org_holder:end")


def _until(check: Callable[[], bool]) -> None:
    assert wait_until(check)


def _position(c: TestClient, auth: Headers, title: str, reports_to: str | None = None) -> str:
    response = c.post("/api/org/positions", json={"title": title, "reports_to": reports_to},
                      headers=auth)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _seat_group(c: TestClient, auth: Headers, position: str, *capabilities: str) -> str:
    """A group granting ``capabilities``, bound to ``position``."""
    gid = c.post("/api/admin/groups", json={"name": f"g-{uuid.uuid4().hex[:8]}"},
                 headers=auth).json()["id"]
    for key in capabilities:
        assert c.put(f"/api/admin/groups/{gid}/capabilities/{key}",
                     headers=auth).status_code == 204
    assert c.put(f"/api/admin/groups/{gid}/members/{position}", headers=auth).status_code == 204
    return gid


def _appoint(c: TestClient, auth: Headers, position: str, holder: str) -> Any:
    return c.put(f"/api/org/positions/{position}/holders/{holder}", headers=auth)


def _me(c: TestClient, auth: Headers) -> Any:
    return c.get("/api/me/entitlements", headers=auth)


def _caps(c: TestClient, auth: Headers) -> list[str]:
    return _me(c, auth).json().get("capabilities", [])


@pytest.fixture
def chart(per_user_client: TestClient, admin: Headers) -> dict[str, str]:
    """Finance Manager at the root, AP Accountant and Payroll beneath it."""
    root = _position(per_user_client, admin, "Finance Manager")
    return {
        "root": root,
        "ap": _position(per_user_client, admin, "AP Accountant", root),
        "payroll": _position(per_user_client, admin, "Payroll", root),
    }


# ── Building the chart ──────────────────────────────────────────────


def test_an_administrator_builds_the_chart(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str],
) -> None:
    c = per_user_client
    alice, _ = _register(c, "alice@example.com")
    assert _appoint(c, admin, chart["ap"], alice).status_code == 201

    positions = {p["title"]: p for p in c.get("/api/org/chart", headers=admin).json()}
    assert set(positions) == {"Finance Manager", "AP Accountant", "Payroll"}
    assert positions["AP Accountant"]["reports_to"] == chart["root"]
    assert [h["email"] for h in positions["AP Accountant"]["holders"]] == ["alice@example.com"]


def test_a_tenant_has_one_root(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str],
) -> None:
    response = per_user_client.post("/api/org/positions", json={"title": "Board"},
                                    headers=admin)
    assert response.status_code == 409


def test_appointing_the_same_person_twice_is_409(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str],
) -> None:
    alice, _ = _register(per_user_client, "alice@example.com")
    _appoint(per_user_client, admin, chart["ap"], alice)
    assert _appoint(per_user_client, admin, chart["ap"], alice).status_code == 409


def test_only_people_are_appointed(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str], postgres_url: str,
) -> None:
    owner, _ = _register(per_user_client, "owner@example.com")
    agent = str(uuid.uuid4())
    _sql(postgres_url, "INSERT INTO principals (id, kind, owner_id) VALUES (%s, 'agent', %s)",
         uuid.UUID(agent), uuid.UUID(owner))
    assert _appoint(per_user_client, admin, chart["ap"], agent).status_code == 403


def test_chart_writes_need_their_capability(
    per_user_client: TestClient, chart: dict[str, str],
) -> None:
    _, auth = _register(per_user_client, "nobody@example.com")
    c = per_user_client
    assert c.get("/api/org/chart", headers=auth).status_code == 403
    assert c.post("/api/org/positions", json={"title": "x", "reports_to": chart["root"]},
                  headers=auth).status_code == 403


# ── Authority belongs to the position ───────────────────────────────


def test_a_seats_groups_follow_whoever_holds_it(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str],
) -> None:
    c = per_user_client
    _seat_group(c, admin, chart["ap"], "authz_group:list")
    alice, alice_auth = _register(c, "alice@example.com")
    assert _caps(c, alice_auth) == []

    _appoint(c, admin, chart["ap"], alice)
    _until(lambda: _caps(c, alice_auth) == ["authz_group:list"])
    me = _me(c, alice_auth).json()
    assert (me["seat_id"], me["acting_for"], me["principal_id"]) == (chart["ap"], chart["ap"],
                                                                      alice)

    assert c.delete(f"/api/org/positions/{chart['ap']}/holders/{alice}",
                    headers=admin).status_code == 204
    _until(lambda: _me(c, alice_auth).json()["seat_id"] is None)
    assert _caps(c, alice_auth) == []


def test_a_person_in_a_seat_acts_on_the_seats_authority_alone(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str], postgres_url: str,
) -> None:
    """Their own groups do not add to the seat's while they act in it."""
    c = per_user_client
    _seat_group(c, admin, chart["ap"], "authz_group:list")
    alice, alice_auth = _register(c, "alice@example.com")
    own = c.post("/api/admin/groups", json={"name": "alice-own"}, headers=admin).json()["id"]
    c.put(f"/api/admin/groups/{own}/capabilities/authz_event:list", headers=admin)
    c.put(f"/api/admin/groups/{own}/members/{alice}", headers=admin)
    _until(lambda: _caps(c, alice_auth) == ["authz_event:list"])

    _appoint(c, admin, chart["ap"], alice)
    _until(lambda: _caps(c, alice_auth) == ["authz_group:list"])


def test_retiring_a_position_ends_its_holdings(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str],
) -> None:
    c = per_user_client
    alice, alice_auth = _register(c, "alice@example.com")
    _appoint(c, admin, chart["payroll"], alice)
    _until(lambda: _me(c, alice_auth).json()["seat_id"] == chart["payroll"])

    assert c.delete(f"/api/org/positions/{chart['payroll']}", headers=admin).status_code == 204
    _until(lambda: _me(c, alice_auth).json()["seat_id"] is None)
    titles = {p["title"] for p in c.get("/api/org/chart?include_retired=true",
                                         headers=admin).json()}
    assert "Payroll" in titles
    assert "Payroll" not in {p["title"] for p in c.get("/api/org/chart", headers=admin).json()}


# ── One seat at a time ──────────────────────────────────────────────


def _choose(c: TestClient, auth: Headers, seat: str) -> Any:
    return c.post("/api/me/seat", json={"seat_id": seat}, headers=auth)


def _as(response: Any) -> Headers:
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_separation_of_duties_holding_two_seats(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str],
) -> None:
    c = per_user_client
    _seat_group(c, admin, chart["ap"], "authz_group:list")         # preparer
    _seat_group(c, admin, chart["payroll"], "authz_principal:list")  # approver
    alice, alice_auth = _register(c, "alice@example.com")
    _appoint(c, admin, chart["ap"], alice)
    _appoint(c, admin, chart["payroll"], alice)

    _until(lambda: _me(c, alice_auth).status_code == 409)
    assert _me(c, alice_auth).json() == {
        "detail": "you hold several seats — choose one to act in", "code": "seat_required"}
    seats = c.get("/api/me/seats", headers=alice_auth).json()
    assert {s["title"] for s in seats["seats"]} == {"AP Accountant", "Payroll"}
    assert seats["chosen"] is None

    as_preparer = _as(_choose(c, alice_auth, chart["ap"]))
    assert _caps(c, as_preparer) == ["authz_group:list"]
    as_approver = _as(_choose(c, as_preparer, chart["payroll"]))
    assert _caps(c, as_approver) == ["authz_principal:list"]
    assert c.get("/api/me/seats", headers=as_approver).json()["chosen"] == chart["payroll"]


def test_choosing_a_seat_you_do_not_hold_is_403(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str],
) -> None:
    _, auth = _register(per_user_client, "alice@example.com")
    assert _choose(per_user_client, auth, chart["ap"]).status_code == 403
    assert _choose(per_user_client, auth, "not-a-uuid").status_code == 403


def test_a_stale_seat_choice_grants_nothing(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str],
) -> None:
    """A token naming a seat no longer held acts in the seat still held."""
    c = per_user_client
    alice, alice_auth = _register(c, "alice@example.com")
    _appoint(c, admin, chart["ap"], alice)
    _appoint(c, admin, chart["payroll"], alice)
    _until(lambda: _me(c, alice_auth).status_code == 409)
    as_ap = _as(_choose(c, alice_auth, chart["ap"]))

    c.delete(f"/api/org/positions/{chart['ap']}/holders/{alice}", headers=admin)
    _until(lambda: _me(c, as_ap).json().get("seat_id") == chart["payroll"])


# ── A manager shapes only beneath their own seat ────────────────────


@pytest.fixture
def manager(per_user_client: TestClient, admin: Headers, chart: dict[str, str]) -> Headers:
    """Bob holds AP Accountant, whose group grants every org_* capability."""
    c = per_user_client
    _seat_group(c, admin, chart["ap"], *ORG_CAPABILITIES)
    bob, auth = _register(c, "bob@example.com")
    _appoint(c, admin, chart["ap"], bob)
    _until(lambda: c.get("/api/org/chart", headers=auth).status_code == 200)
    return auth


def test_a_manager_creates_and_shapes_their_own_team(
    per_user_client: TestClient, manager: Headers, chart: dict[str, str],
) -> None:
    c = per_user_client
    intake = _position(c, manager, "AP Intake", chart["ap"])
    matching = _position(c, manager, "AP Matching", chart["ap"])
    assert c.patch(f"/api/org/positions/{intake}", json={"title": "AP Intake, Colombo"},
                   headers=manager).status_code == 200
    assert c.patch(f"/api/org/positions/{matching}", json={"reports_to": intake},
                   headers=manager).status_code == 200
    assert c.delete(f"/api/org/positions/{intake}", headers=manager).status_code == 403
    assert c.delete(f"/api/org/positions/{matching}", headers=manager).status_code == 204
    assert c.delete(f"/api/org/positions/{intake}", headers=manager).status_code == 204


def test_a_restricted_manager_appoints_to_a_seat_restricted_like_them(
    per_user_client: TestClient, admin: Headers, manager: Headers, chart: dict[str, str],
) -> None:
    """CRADLE-DECISIONS.md #81: the reach check judges a seat's group as the seat's
    own restrictions narrow it — what the appointee really gets — not the group alone."""
    c = per_user_client

    def kandy_only(seat: str) -> None:
        assert c.post("/api/admin/restrictions", headers=admin, json={
            "scope": "principal", "target_id": seat, "resource": "org_chart",
            "row_predicate": {"field": "branch", "op": "eq", "value": "Kandy"},
        }).status_code == 201

    kandy_only(chart["ap"])
    _until(lambda: "org_chart" in _me(c, manager).json()["row_filters"])
    intake = _position(c, manager, "AP Intake", chart["ap"])
    open_seat = _position(c, manager, "AP Matching", chart["ap"])
    for row in c.get(f"/api/admin/principals/{open_seat}", headers=admin).json()["restrictions"]:
        assert c.delete(f"/api/admin/restrictions/{row['id']}", headers=admin).status_code == 204
    for row in c.get(f"/api/admin/principals/{intake}", headers=admin).json()["restrictions"]:
        assert c.delete(f"/api/admin/restrictions/{row['id']}", headers=admin).status_code == 204
    kandy_only(intake)
    for seat in (intake, open_seat):
        _seat_group(c, admin, seat, "org_chart:read")    # the group itself: unfiltered
    carol, _ = _register(c, "carol@example.com")

    assert _appoint(c, manager, intake, carol).status_code == 201
    refused = _appoint(c, manager, open_seat, carol)
    assert refused.status_code == 403
    assert "filters org_chart rows less strictly" in refused.json()["detail"]


def _restrict(c: TestClient, auth: Headers, position: str, home: str) -> None:
    response = c.post("/api/admin/restrictions", headers=auth, json={
        "scope": "principal", "target_id": position, "resource": "example_invoice",
        "denied_columns": ["bank_account"],
        "row_predicate": {"field": "home", "op": "eq", "value": home}})
    assert response.status_code == 201, response.text


def _restrictions(c: TestClient, auth: Headers, position: str) -> list[tuple[Any, ...]]:
    detail = c.get(f"/api/admin/principals/{position}", headers=auth).json()
    return [(r["resource"], r["denied_columns"], r["row_predicate"])
            for r in detail["restrictions"]]


def test_a_new_position_starts_with_its_managers_restrictions(
    per_user_client: TestClient, admin: Headers, manager: Headers, chart: dict[str, str],
) -> None:
    """CRADLE-DECISIONS.md #82: a copy of the parent seat's own rows, all the way down."""
    c = per_user_client
    _restrict(c, admin, chart["ap"], "Kandy")
    kandy = [("example_invoice", ["bank_account"],
              {"field": "home", "op": "eq", "value": "Kandy"})]

    created = c.post("/api/org/positions", json={"title": "AP Intake", "reports_to": chart["ap"]},
                     headers=manager)
    assert created.json()["restrictions"] == 1
    intake = created.json()["id"]
    clerk = _position(c, manager, "Intake Clerk", intake)
    assert _restrictions(c, admin, intake) == kandy == _restrictions(c, admin, clerk)
    assert _restrictions(c, admin, _position(c, admin, "Treasury", chart["root"])) == []

    # A copy, not a link: moving the seat, or changing its old manager, leaves it as it is.
    assert c.patch(f"/api/org/positions/{clerk}", json={"reports_to": chart["ap"]},
                   headers=manager).status_code == 200
    _restrict(c, admin, chart["ap"], "Galle")
    assert _restrictions(c, admin, clerk) == kandy


def test_a_person_in_an_inherited_seat_is_held_to_its_rows(
    per_user_client: TestClient, admin: Headers, manager: Headers, chart: dict[str, str],
) -> None:
    c = per_user_client
    _restrict(c, admin, chart["ap"], "Kandy")
    intake = _position(c, manager, "AP Intake", chart["ap"])
    _seat_group(c, admin, intake, "org_chart:read")
    carol, auth = _register(c, "carol@example.com")
    assert _appoint(c, admin, intake, carol).status_code == 201

    def held() -> bool:
        me = _me(c, auth).json()
        return me.get("capabilities") == ["org_chart:read"] and (
            me["denied_columns"].get("example_invoice") == ["bank_account"]
            and "Kandy" in str(me["row_filters"].get("example_invoice")))
    _until(held)


@pytest.mark.parametrize("attempt", [
    "create a root",
    "create beside their seat",
    "rename their own seat",
    "retire their own seat",
    "move a peer",
    "move their team out",
    "appoint to their own seat",
])
def test_a_manager_cannot_reach_outside_their_part_of_the_chart(
    per_user_client: TestClient, manager: Headers, chart: dict[str, str], attempt: str,
) -> None:
    c = per_user_client
    team = _position(c, manager, "AP Intake", chart["ap"])
    carol, _ = _register(c, "carol@example.com")
    response = {
        "create a root": lambda: c.post("/api/org/positions", json={"title": "x"},
                                        headers=manager),
        "create beside their seat": lambda: c.post(
            "/api/org/positions", json={"title": "x", "reports_to": chart["root"]},
            headers=manager),
        "rename their own seat": lambda: c.patch(
            f"/api/org/positions/{chart['ap']}", json={"title": "Head of AP"}, headers=manager),
        "retire their own seat": lambda: c.delete(f"/api/org/positions/{chart['ap']}",
                                                  headers=manager),
        "move a peer": lambda: c.patch(f"/api/org/positions/{chart['payroll']}",
                                       json={"reports_to": chart["ap"]}, headers=manager),
        "move their team out": lambda: c.patch(f"/api/org/positions/{team}",
                                               json={"reports_to": chart["payroll"]},
                                               headers=manager),
        "appoint to their own seat": lambda: _appoint(c, manager, chart["ap"], carol),
    }[attempt]()
    assert response.status_code == 403, response.text


def test_a_position_cannot_be_moved_beneath_itself(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str],
) -> None:
    c = per_user_client
    team = _position(c, admin, "AP Intake", chart["ap"])
    for target in (team, chart["ap"]):
        response = c.patch(f"/api/org/positions/{chart['ap']}", json={"reports_to": target},
                           headers=admin)
        assert response.status_code == 403
        assert "beneath itself" in response.json()["detail"]


def test_appointing_cannot_hand_out_authority_you_lack(
    per_user_client: TestClient, admin: Headers, manager: Headers, chart: dict[str, str],
) -> None:
    """Bob's seat holds no authz_principal:list, so he cannot appoint anyone to a
    seat that grants it — appointment passes the group escalation rule."""
    c = per_user_client
    team = _position(c, manager, "AP Intake", chart["ap"])
    _seat_group(c, admin, team, "authz_principal:list")
    carol, _ = _register(c, "carol@example.com")
    response = _appoint(c, manager, team, carol)
    assert response.status_code == 403
    assert "beyond your reach" in response.json()["detail"]


# ── Tenancy ─────────────────────────────────────────────────────────


def test_another_tenants_chart_is_invisible(
    per_user_client: TestClient, admin: Headers, chart: dict[str, str], postgres_url: str,
) -> None:
    c = per_user_client
    other, other_auth = _register(c, "other@example.com")
    _sql(postgres_url, "UPDATE principals SET tenant_id = %s WHERE id = %s",
         uuid.UUID("00000000-0000-0000-0000-00000000000b"), uuid.UUID(other))
    _make_admin(postgres_url, "other@example.com")
    _until(lambda: c.get("/api/org/chart", headers=other_auth).status_code == 200)

    assert c.get("/api/org/chart", headers=other_auth).json() == []
    assert c.patch(f"/api/org/positions/{chart['ap']}", json={"title": "mine now"},
                   headers=other_auth).status_code == 404
    own_root = _position(c, other_auth, "Managing Director")  # its own tenant's root
    assert own_root


# ── Choosing the seat, as a pure rule ───────────────────────────────


def test_choose_seat_rule() -> None:
    from fastapi import HTTPException

    from agent.routes.identity import choose_seat

    assert choose_seat(frozenset(), None) is None
    assert choose_seat(frozenset(), "a") is None
    assert choose_seat(frozenset({"a"}), None) == "a"
    assert choose_seat(frozenset({"a"}), "b") == "a"
    assert choose_seat(frozenset({"a", "b"}), "b") == "b"
    with pytest.raises(HTTPException) as refused:
        choose_seat(frozenset({"a", "b"}), None)
    assert refused.value.status_code == 409
