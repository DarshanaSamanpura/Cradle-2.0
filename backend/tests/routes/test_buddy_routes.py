"""The administrator's buddy settings and a person's own buddy, over HTTP
(CRADLE-DECISIONS.md #114, Major Task 2 of the buddy plan).

Real app, database and permission cache. The administrator is the fixture's, given
``org_buddy:*`` and ``buddy:*`` by ``make authz-grant``."""

from __future__ import annotations

from typing import Any

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent.authz import Principal
from agent.authz.decisions import resolve_subject
from agent.seats import buddies
from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _register, _sql
from tests.routes.test_buddies import _buddy, _calls, _uid
from tests.routes.test_org_chart_routes import _seat_group

Headers = dict[str, str]
OWN = ("buddy:read", "buddy:withhold")


def _people(c: TestClient, auth: Headers) -> dict[str, dict[str, Any]]:
    answer = c.get("/api/org/buddies", headers=auth)
    assert answer.status_code == 200, answer.text
    return {p["email"]: p for p in answer.json()["items"]}


def _audited(url: str, event_key: str) -> list[dict[str, Any]]:
    return _sql(url, "SELECT details FROM audit_log WHERE event_key = %s", event_key)


def _may(url: str, buddy: dict[str, Any], person: str, seat: str, capability: str) -> bool:
    with psycopg.connect(url, row_factory=dict_row) as conn:
        agent = Principal(id=buddy["agent"], kind="agent", seat_id=buddy["id"],
                          permissions=resolve_subject(conn, buddy["id"]))
        human = Principal(id=person, kind="human", seat_id=seat,
                          permissions=resolve_subject(conn, seat))
    held = buddies.for_person(agent, human).permissions
    return held is not None and held.allows(capability)


# ── Switches ─────────────────────────────────────────────────────────


def test_a_groups_outside_users_switched_on_and_one_off_the_persons_switch_wins(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin = per_user_client, org["admin"]
    olive, _ = _register(c, "olive@example.com")
    oscar, _ = _register(c, "oscar@example.com")
    occupants = _seat_group(c, admin, olive)
    assert c.put(f"/api/admin/groups/{occupants}/members/{oscar}",
                 headers=admin).status_code == 204
    assert _people(c, admin)["olive@example.com"]["state"] == "none"

    on = c.put(f"/api/org/buddies/switches/group/{occupants}", json={"on": True},
               headers=admin)
    assert on.status_code == 200, on.text
    assert on.json()["opened"] == 2
    off = c.put(f"/api/org/buddies/switches/person/{oscar}", json={"on": False},
                headers=admin)
    assert off.status_code == 200 and off.json()["paused"] == 1
    people = _people(c, admin)
    assert (people["olive@example.com"]["state"], people["oscar@example.com"]["state"]) == (
        "working", "paused")
    assert people["oscar@example.com"]["switched_off_by_administrator"] is True
    assert people["olive@example.com"]["calls_per_day"] == 50
    assert (people["alice@example.com"]["on_chart"], people["alice@example.com"]["state"]) == (
        True, "working")

    rules = c.get("/api/org/buddies/rules", headers=admin).json()["items"]
    assert [(r["kind"], r["scope"], r["target_id"], r["value"]) for r in rules] == [
        ("switch", "group", occupants, True), ("switch", "person", oscar, False)]
    assert rules[0]["target_name"].startswith("g-")  # the group's name
    assert rules[1]["target_name"] == "oscar@example.com"

    back = c.delete(f"/api/org/buddies/switches/person/{oscar}", headers=admin)
    assert back.status_code == 200 and back.json()["resumed"] == 1
    assert _people(c, admin)["oscar@example.com"]["state"] == "working"
    assert wait_until(lambda: len(_audited(postgres_url, "org_buddy.switch.succeeded")) == 3)


def test_a_switch_names_a_group_or_person_of_your_tenant(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, admin = per_user_client, org["admin"]
    wrong = c.put("/api/org/buddies/switches/team/x", json={"on": True}, headers=admin)
    assert wrong.status_code == 422, wrong.text
    seat = c.put(f"/api/org/buddies/switches/person/{org['seats']['ap']}", json={"on": True},
                 headers=admin)
    assert seat.status_code == 404, seat.text  # a position is not a person


# ── Budgets ──────────────────────────────────────────────────────────


def test_budgets_for_the_company_a_group_and_a_person(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin = per_user_client, org["admin"]
    alice = _uid(postgres_url, "alice@example.com")
    buddy = _buddy(postgres_url, alice)
    assert buddy is not None

    def put(scope: str, target: str, calls: int) -> None:
        answer = c.put(f"/api/org/buddies/budgets/{scope}/{target}",
                       json={"calls_per_day": calls}, headers=admin)
        assert answer.status_code == 200, answer.text

    put("company", "chart", 200)
    assert _calls(postgres_url, buddy["id"]) == 200
    put("company", "chart", 150)  # replaced, not added
    assert _calls(postgres_url, buddy["id"]) == 150
    put("group", org["groups"]["ap"], 90)
    assert _calls(postgres_url, buddy["id"]) == 90
    put("person", alice, 400)
    assert _calls(postgres_url, buddy["id"]) == 400
    assert c.delete(f"/api/org/buddies/budgets/person/{alice}",
                    headers=admin).status_code == 200
    assert _calls(postgres_url, buddy["id"]) == 90

    bad = c.put("/api/org/buddies/budgets/company/everyone", json={"calls_per_day": 1},
                headers=admin)
    assert bad.status_code == 422, bad.text
    huge = c.put(f"/api/org/buddies/budgets/person/{alice}",
                 json={"calls_per_day": 10**6}, headers=admin)
    assert huge.status_code == 422, huge.text


# ── Narrowing ────────────────────────────────────────────────────────


def test_a_person_withholds_from_their_own_buddy_and_gives_it_back(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin, ap = per_user_client, org["admin"], org["seats"]["ap"]
    alice_auth = org["people"]["alice"]
    _seat_group(c, admin, ap, *OWN)
    alice = _uid(postgres_url, "alice@example.com")
    buddy = _buddy(postgres_url, alice)
    assert buddy is not None
    assert wait_until(lambda: c.get("/api/me/buddy", headers=alice_auth).status_code == 200)
    assert _may(postgres_url, buddy, alice, ap, "example_payment_run:prepare")

    put = c.put("/api/me/buddy/withheld/example_payment_run:prepare", headers=alice_auth)
    assert put.status_code == 204, put.text
    assert not _may(postgres_url, buddy, alice, ap, "example_payment_run:prepare")
    assert c.put(f"/api/org/buddies/withheld/{org['groups']['ap']}/example_invoice:match",
                 headers=admin).status_code == 204
    assert not _may(postgres_url, buddy, alice, ap, "example_invoice:match")

    mine = c.get("/api/me/buddy", headers=alice_auth).json()
    assert mine["buddy"]["id"] == buddy["id"] and mine["buddy"]["calls_per_day"] == 300
    assert [(w["capability"], w["by"]) for w in mine["withheld"]] == [
        ("example_invoice:match", "administrator"), ("example_payment_run:prepare", "you")]

    assert c.delete("/api/me/buddy/withheld/example_payment_run:prepare",
                    headers=alice_auth).status_code == 204
    assert _may(postgres_url, buddy, alice, ap, "example_payment_run:prepare")
    unknown = c.put("/api/me/buddy/withheld/no_such:thing", headers=alice_auth)
    assert unknown.status_code == 404, unknown.text
    assert wait_until(lambda: len(_audited(postgres_url, "buddy.withhold.succeeded")) == 2)


def test_someone_with_no_buddy_is_told_to_ask_their_administrator(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    mine = per_user_client.get("/api/me/buddy", headers=org["admin"]).json()
    assert mine["buddy"] is None and "ask your administrator" in mine["message"]


def test_without_the_capability_each_is_refused(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, bob = per_user_client, org["people"]["bob"]
    for answer in (
        c.get("/api/org/buddies", headers=bob),
        c.get("/api/org/buddies/rules", headers=bob),
        c.put(f"/api/org/buddies/switches/group/{org['groups']['ap']}", json={"on": False},
              headers=bob),
        c.put("/api/org/buddies/budgets/company/chart", json={"calls_per_day": 1},
              headers=bob),
        c.put(f"/api/org/buddies/withheld/{org['groups']['ap']}/example_invoice:read",
              headers=bob),
        c.get("/api/me/buddy", headers=bob),
        c.put("/api/me/buddy/withheld/example_invoice:read", headers=bob),
    ):
        assert answer.status_code == 403, answer.text
