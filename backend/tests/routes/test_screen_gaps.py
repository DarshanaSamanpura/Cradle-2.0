"""Gaps the frontend validation found — what the server tells a screen so the
screen never works it out itself (CRADLE-DECISIONS.md #39).

Where a vacant seat's items go; which seat an inbox item is addressed to; plain
words for the events a seat could work on; positions in the directory, so a
group can be bound to a seat; and access changes kept in full in the audit trail.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi.testclient import TestClient

from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _register, _sql
from tests.routes.test_inbox_deadlines import _release, _vacate_ap
from tests.routes.test_org_chart_routes import _position

Headers = dict[str, str]


def _chart(c: TestClient, auth: Headers) -> dict[str, dict[str, Any]]:
    return {p["title"]: p for p in c.get("/api/org/chart", headers=auth).json()}


def test_a_vacant_seat_says_where_its_items_go_however_far_up(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, admin = per_user_client, inbox_org["admin"]
    _position(c, admin, "AP Clerk", inbox_org["seats"]["ap"])
    before = _chart(c, admin)
    assert before["AP Accountant"]["vacant"] is False and before["AP Accountant"]["items_go_to"] is None
    assert before["AP Clerk"]["items_go_to"]["title"] == "AP Accountant"
    assert before["AP Payment Preparation"]["vacant"] is False  # an agent seat is never vacant

    _vacate_ap(c, inbox_org)
    after = _chart(c, admin)
    finance = {"id": inbox_org["seats"]["root"], "title": "Finance Manager"}
    assert after["AP Accountant"]["items_go_to"] == finance
    assert after["AP Clerk"]["items_go_to"] == finance  # past the vacant seat between


def test_an_item_names_the_seat_it_is_addressed_to(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, fiona = per_user_client, inbox_org["people"]["fiona"]
    item = _release(inbox_org)
    _vacate_ap(c, inbox_org)
    [listed] = [i for i in c.get("/api/inbox", headers=fiona).json()["items"] if i["id"] == item]
    assert (listed["addressed_to"], listed["addressed_to_id"]) == ("AP Accountant", inbox_org["seats"]["ap"])
    detail = c.get(f"/api/inbox/{item}", headers=fiona).json()
    assert detail["addressed_to"] == "AP Accountant"


def test_the_seat_page_says_what_each_event_means(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    seat = inbox_org["payments"]["id"]
    detail = per_user_client.get(f"/api/org/agents/{seat}", headers=inbox_org["people"]["alice"]).json()
    words = detail["event_descriptions"]
    assert detail["subscribable"] and set(detail["subscribable"]) <= set(words)
    assert all(isinstance(words[k], str) and words[k] for k in detail["subscribable"])


def test_positions_are_in_the_directory_by_title_and_implicit_seats_are_not(
    per_user_client: TestClient, inbox_org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin = per_user_client, inbox_org["admin"]
    found = c.get("/api/admin/principals", params={"q": "payroll"}, headers=admin).json()["items"]
    assert [(p["kind"], p["title"], p["email"]) for p in found] == [("position", "Payroll", None)]
    by_word = c.get("/api/admin/principals", params={"q": "accountant"}, headers=admin).json()["items"]
    assert [p["title"] for p in by_word] == ["AP Accountant"]
    payroll = found[0]["id"]
    gid = c.post("/api/admin/groups", json={"name": "payroll-desk"}, headers=admin).json()["id"]
    assert c.put(f"/api/admin/groups/{gid}/members/{payroll}", headers=admin).status_code == 204
    [member] = c.get(f"/api/admin/groups/{gid}", headers=admin).json()["members"]
    assert (member["kind"], member["title"]) == ("position", "Payroll")
    implicit = _sql(postgres_url, "SELECT count(*) AS n FROM positions WHERE implicit_for IS NOT NULL")[0]["n"]
    listed = {p["id"] for p in c.get("/api/admin/principals", params={"limit": 200}, headers=admin).json()["items"]}
    implicit_ids = {str(r["id"]) for r in _sql(postgres_url, "SELECT id FROM positions WHERE implicit_for IS NOT NULL")}
    assert implicit == len(implicit_ids) and not listed & implicit_ids


def test_access_changes_are_kept_in_full_in_the_audit_trail(
    per_user_client: TestClient, inbox_org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin = per_user_client, inbox_org["admin"]
    member, _ = _register(c, "member@example.com")
    gid = c.post("/api/admin/groups", json={"name": "auditors"}, headers=admin).json()["id"]
    assert c.put(f"/api/admin/groups/{gid}/capabilities/org_chart:read", headers=admin).status_code == 204
    assert c.put(f"/api/admin/groups/{gid}/members/{member}", headers=admin).status_code == 204
    rule = {"field": "department", "op": "eq", "value": "finance"}
    made = c.post("/api/admin/restrictions", headers=admin, json={
        "scope": "group", "target_id": gid, "resource": "example_employee",
        "denied_columns": ["salary"], "row_predicate": rule}).json()
    other = c.post("/api/admin/restrictions", headers=admin, json={
        "scope": "group", "target_id": gid, "resource": "example_invoice", "denied_columns": ["iban"]}).json()
    assert c.delete(f"/api/admin/restrictions/{other['id']}", headers=admin).status_code == 204
    assert c.delete(f"/api/admin/groups/{gid}", headers=admin).status_code == 204

    def details(key: str, entity: str) -> Any:
        rows = _sql(postgres_url, "SELECT details FROM audit_log WHERE event_key = %s AND entity_id = %s",
                    key, entity)
        return rows[0]["details"] if rows else None

    assert wait_until(lambda: details("authz_group.delete.succeeded", gid) is not None)
    created = details("authz_restriction.create.succeeded", made["id"])
    assert (created["denied_columns"], created["row_predicate"]) == (["salary"], rule)
    lifted = details("authz_restriction.delete.succeeded", other["id"])
    assert (lifted["resource"], lifted["denied_columns"]) == ("example_invoice", ["iban"])
    deleted = details("authz_group.delete.succeeded", gid)
    assert deleted["name"] == "auditors" and deleted["capabilities"] == ["org_chart:read"]
    assert deleted["members"] == [str(uuid.UUID(member))]
    assert [(r["resource"], r["denied_columns"]) for r in deleted["restrictions"]] == [("example_employee", ["salary"])]
