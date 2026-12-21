"""Buddies (CRADLE-DECISIONS.md #114): every person on the chart gets a chat-only
personal agent beneath their implicit seat, opened, paused and retired by Cradle;
its rights are the seat its person acts in when they ask, less what is withheld.

Real app, database and permission resolution. Switches and budgets are written as
rows here — the administrator's services for them are Major Task 2."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent.authz import NotPermitted, Principal
from agent.authz.decisions import AGENT_INBOX, authorize, resolve_subject
from agent.seats import buddies
from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _register, _sql
from tests.routes.test_org_chart_routes import _appoint, _seat_group

Headers = dict[str, str]


@pytest.fixture
def configured() -> Iterator[None]:
    yield
    buddies.configure(buddies.Config())


def _uid(url: str, email: str) -> str:
    return str(_sql(url, "SELECT id FROM users WHERE email = %s", email)[0]["id"])


def _buddy(url: str, person: str, *, live: bool = True) -> dict[str, Any] | None:
    rows = _sql(url, "SELECT b.id::text AS id, b.reports_to::text AS reports_to, b.title, "
                     "b.template_ref, b.retired_at, b.stopped_at, b.stop_reason, "
                     "b.stopped_by_switch, i.implicit_for::text AS beneath_implicit_of, "
                     "(SELECT a.id::text FROM principals a WHERE a.owner_id = b.id) AS agent "
                     "FROM positions b LEFT JOIN positions i ON i.id = b.reports_to "
                     "WHERE b.buddy_for = %s AND (b.retired_at IS NULL) = %s", person, live)
    return rows[0] if rows else None


def _calls(url: str, seat: str) -> float:
    return float(_sql(url, "SELECT cap FROM seat_budgets WHERE seat_id = %s "
                           "AND metric = 'calls' AND period = 'day'", seat)[0]["cap"])


def _switch(url: str, scope: str, target: str, on: bool, by: str) -> None:
    _sql(url, "INSERT INTO buddy_switches (scope, target_id, switched_on, set_by) "
              "VALUES (%s, %s, %s, %s) ON CONFLICT (scope, target_id) "
              "DO UPDATE SET switched_on = EXCLUDED.switched_on", scope, target, on, by)


def _withhold(url: str, scope: str, target: str, capability: str, by: str) -> None:
    _sql(url, "INSERT INTO buddy_withheld (scope, target_id, capability, set_by) "
              "VALUES (%s, %s, %s, %s)", scope, target, capability, by)


def _budget(url: str, scope: str, target: str | None, calls: int, by: str,
            on_chart: bool | None = None) -> None:
    _sql(url, "INSERT INTO buddy_budgets (scope, target_id, on_chart, calls_per_day, set_by) "
              "VALUES (%s, %s, %s, %s, %s)", scope, target, on_chart, calls, by)


def _acting(url: str, buddy: dict[str, Any], person: str, seat: str | None) -> Principal:
    """The buddy acting for ``person`` in ``seat`` — as a chat turn will build it."""
    with psycopg.connect(url, row_factory=dict_row) as conn:
        agent = Principal(id=buddy["agent"], kind="agent", seat_id=buddy["id"],
                          permissions=resolve_subject(conn, buddy["id"]))
        human = Principal(id=person, kind="human", seat_id=seat,
                          permissions=resolve_subject(conn, seat or person))
    return buddies.for_person(agent, human)


def _seat_capabilities(url: str, seat: str) -> frozenset[str]:
    with psycopg.connect(url, row_factory=dict_row) as conn:
        return resolve_subject(conn, seat).capabilities


# ── Opened, retired and reopened with the chart ─────────────────────


def test_placing_a_person_opens_their_buddy_beneath_their_implicit_seat(
    org: dict[str, Any], postgres_url: str,
) -> None:
    alice = _uid(postgres_url, "alice@example.com")
    buddy = _buddy(postgres_url, alice)
    assert buddy is not None
    assert (buddy["beneath_implicit_of"], buddy["title"], buddy["template_ref"]) == (
        alice, "alice@example.com's assistant", "cradle:buddy")
    assert _calls(postgres_url, buddy["id"]) == 300
    admin = _uid(postgres_url, "admin@example.com")
    assert _buddy(postgres_url, admin) is None  # holds no position: none
    assert buddies.ensure_buddies() == buddies.Reconciled()  # in step already


def test_buddies_are_not_on_the_chart(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    chart = per_user_client.get("/api/org/chart", headers=org["admin"]).json()
    positions = chart["positions"] if isinstance(chart, dict) else chart
    assert not [p for p in positions if "assistant" in p["title"]]


def test_leaving_retires_it_with_its_records_and_coming_back_reopens_it(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin, ap = per_user_client, org["admin"], org["seats"]["ap"]
    alice = _uid(postgres_url, "alice@example.com")
    first = _buddy(postgres_url, alice)
    assert first is not None
    assert c.delete(f"/api/org/positions/{ap}/holders/{alice}", headers=admin).status_code == 204
    assert _buddy(postgres_url, alice) is None
    retired = _buddy(postgres_url, alice, live=False)
    assert retired is not None and retired["id"] == first["id"]

    assert _appoint(c, admin, ap, alice).status_code == 201
    again = _buddy(postgres_url, alice)
    assert again is not None and again["id"] == first["id"]  # same seat, same memory
    held = _sql(postgres_url, "SELECT count(*) AS n FROM position_holders "
                              "WHERE position_id = %s AND until IS NULL", first["id"])
    assert held[0]["n"] == 1


def test_off_opens_no_more(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str, configured: None,
) -> None:
    buddies.configure(buddies.Config(enabled=False))
    uid, _ = _register(per_user_client, "dora@example.com")
    assert _appoint(per_user_client, org["admin"], org["seats"]["payroll"], uid
                    ).status_code == 201
    assert _buddy(postgres_url, uid) is None
    assert buddies.ensure_buddies() == buddies.Reconciled()


# ── Switches ─────────────────────────────────────────────────────────


def test_an_outside_user_has_none_until_their_group_or_they_are_switched_on(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin = per_user_client, org["admin"]
    by = _uid(postgres_url, "admin@example.com")
    olive, _ = _register(c, "olive@example.com")
    buddies.ensure_buddies()
    assert _buddy(postgres_url, olive) is None

    occupants = _seat_group(c, admin, olive)  # her own group, off the chart
    _switch(postgres_url, "group", occupants, True, by)
    assert buddies.ensure_buddies().opened == 1
    buddy = _buddy(postgres_url, olive)
    assert buddy is not None and _calls(postgres_url, buddy["id"]) == 50

    _switch(postgres_url, "person", olive, False, by)  # her own switch beats the group's
    assert buddies.ensure_buddies().paused == 1
    paused = _buddy(postgres_url, olive)
    assert paused is not None and paused["id"] == buddy["id"]  # paused, not removed
    assert (paused["stop_reason"], paused["stopped_by_switch"]) == (buddies.STOP_REASON, True)

    _sql(postgres_url, "DELETE FROM buddy_switches WHERE scope = 'person'")
    assert buddies.ensure_buddies().resumed == 1
    resumed = _buddy(postgres_url, olive)
    assert resumed is not None and resumed["stopped_at"] is None


def test_a_manager_cannot_resume_a_buddy_the_administrator_switched_off(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin = per_user_client, org["admin"]
    by = _uid(postgres_url, "admin@example.com")
    olive, auth = _register(c, "olive@example.com")
    _seat_group(c, admin, olive, "org_agent:resume", "org_agent:stop")
    _switch(postgres_url, "person", olive, True, by)
    buddies.ensure_buddies()
    buddy = _buddy(postgres_url, olive)
    assert buddy is not None
    _switch(postgres_url, "person", olive, False, by)
    buddies.ensure_buddies()

    resumed = c.post(f"/api/org/agents/{buddy['id']}/resume", headers=auth)
    assert resumed.status_code == 403, resumed.text
    assert "only they can switch it back on" in resumed.json()["detail"]
    still = _buddy(postgres_url, olive)
    assert still is not None and still["stopped_at"] is not None


def test_a_group_switched_off_pauses_its_peoples_buddies_on_the_chart(
    org: dict[str, Any], postgres_url: str,
) -> None:
    by = _uid(postgres_url, "admin@example.com")
    _switch(postgres_url, "group", org["groups"]["payroll"], False, by)
    assert buddies.ensure_buddies().paused == 1
    bob = _buddy(postgres_url, _uid(postgres_url, "bob@example.com"))
    alice = _buddy(postgres_url, _uid(postgres_url, "alice@example.com"))
    assert bob is not None and bob["stopped_by_switch"]
    assert alice is not None and alice["stopped_at"] is None


# ── Budgets ──────────────────────────────────────────────────────────


def test_a_persons_budget_beats_their_groups_which_beats_the_companys(
    org: dict[str, Any], postgres_url: str,
) -> None:
    by = _uid(postgres_url, "admin@example.com")
    alice = _uid(postgres_url, "alice@example.com")
    buddy = _buddy(postgres_url, alice)
    assert buddy is not None
    _budget(postgres_url, "company", None, 120, by, on_chart=True)
    buddies.ensure_buddies()
    assert _calls(postgres_url, buddy["id"]) == 120
    _budget(postgres_url, "group", org["groups"]["ap"], 80, by)
    buddies.ensure_buddies()
    assert _calls(postgres_url, buddy["id"]) == 80
    _budget(postgres_url, "person", alice, 500, by)
    buddies.ensure_buddies()
    assert _calls(postgres_url, buddy["id"]) == 500


# ── Rights: the acting seat, less what is withheld ───────────────────


def test_its_rights_are_the_acting_seats_and_its_way_up(
    org: dict[str, Any], postgres_url: str,
) -> None:
    alice, ap = _uid(postgres_url, "alice@example.com"), org["seats"]["ap"]
    buddy = _buddy(postgres_url, alice)
    assert buddy is not None
    acting = _acting(postgres_url, buddy, alice, ap)
    assert acting.permissions is not None
    assert acting.permissions.capabilities == _seat_capabilities(postgres_url, ap) | AGENT_INBOX
    assert acting.on_behalf_of == alice
    assert not acting.permissions.allows("org_schedule:create")  # never its own schedules


def test_on_its_own_it_may_do_nothing(org: dict[str, Any], postgres_url: str) -> None:
    alice = _uid(postgres_url, "alice@example.com")
    buddy = _buddy(postgres_url, alice)
    assert buddy is not None
    with psycopg.connect(postgres_url, row_factory=dict_row) as conn:
        alone = Principal(id=buddy["agent"], kind="agent", seat_id=buddy["id"],
                          permissions=resolve_subject(conn, buddy["id"]))
    with pytest.raises(NotPermitted):
        authorize(alone, "example_invoice:read")


def test_someone_in_two_seats_gets_each_seats_rights_in_turn(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin, seats = per_user_client, org["admin"], org["seats"]
    alice = _uid(postgres_url, "alice@example.com")
    assert _appoint(c, admin, seats["payroll"], alice).status_code == 201
    buddy = _buddy(postgres_url, alice)
    assert buddy is not None
    in_ap = _acting(postgres_url, buddy, alice, seats["ap"]).permissions
    in_payroll = _acting(postgres_url, buddy, alice, seats["payroll"]).permissions
    assert in_ap is not None and in_payroll is not None
    assert in_ap.allows("example_invoice:match")
    assert not in_payroll.allows("example_invoice:match")  # payroll's rights only
    assert in_payroll.capabilities == _seat_capabilities(postgres_url, seats["payroll"]) \
        | AGENT_INBOX


def test_what_the_person_or_an_administrator_withholds_is_gone(
    org: dict[str, Any], postgres_url: str,
) -> None:
    alice, ap = _uid(postgres_url, "alice@example.com"), org["seats"]["ap"]
    by = _uid(postgres_url, "admin@example.com")
    buddy = _buddy(postgres_url, alice)
    assert buddy is not None
    _withhold(postgres_url, "person", alice, "example_payment_run:prepare", alice)
    _withhold(postgres_url, "group", org["groups"]["ap"], "example_supplier_message:send", by)
    held = _acting(postgres_url, buddy, alice, ap).permissions
    assert held is not None
    assert not held.allows("example_payment_run:prepare")
    assert not held.allows("example_supplier_message:send")
    assert held.allows("example_invoice:match")


def test_a_group_the_person_gains_shows_on_the_next_call(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin, payroll = per_user_client, org["admin"], org["seats"]["payroll"]
    bob = _uid(postgres_url, "bob@example.com")
    buddy = _buddy(postgres_url, bob)
    assert buddy is not None
    before = _acting(postgres_url, buddy, bob, payroll).permissions
    assert before is not None and not before.allows("example_invoice:match")
    _seat_group(c, admin, payroll, "example_invoice:match")
    after = _acting(postgres_url, buddy, bob, payroll).permissions
    assert after is not None and after.allows("example_invoice:match")


# ── Chat only: Cradle keeps it ───────────────────────────────────────


def test_it_cannot_be_scheduled_subscribed_delegated_moved_or_retired(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin = per_user_client, org["admin"]
    by = _uid(postgres_url, "admin@example.com")
    olive, auth = _register(c, "olive@example.com")  # no seat: she manages her own agents
    _seat_group(c, admin, olive, "org_agent:subscribe", "org_agent:delegate",
                "org_agent:retire", "org_agent:set_layer", "org_schedule:create",
                "example_invoice:read")
    _switch(postgres_url, "person", olive, True, by)
    buddies.ensure_buddies()
    buddy = _buddy(postgres_url, olive)
    assert buddy is not None
    seat = buddy["id"]
    assert wait_until(lambda: c.get("/api/me/entitlements", headers=auth).status_code == 200)
    attempts = [
        c.post(f"/api/org/agents/{seat}/schedules", headers=auth,
               json={"instruction": "Every Monday, summarise overdue invoices",
                     "rrule": "FREQ=WEEKLY;BYDAY=MO;BYHOUR=8"}),
        c.post(f"/api/org/agents/{seat}/subscriptions", headers=auth,
               json={"event_key": "example_invoice.read.succeeded"}),
        c.put(f"/api/org/agents/{seat}/delegations/example_invoice:read", headers=auth),
        c.put(f"/api/org/agents/{seat}/layer", headers=auth, json={"layer": "system"}),
        c.delete(f"/api/org/agents/{seat}", headers=auth),
    ]
    for answer in attempts:
        assert answer.status_code == 403, answer.text
        assert "a buddy is its person's chat assistant" in answer.json()["detail"]
    alive = _buddy(postgres_url, olive)
    assert alive is not None and alive["id"] == seat


def test_my_agents_never_lists_the_persons_buddy(
    per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
) -> None:
    c, admin = per_user_client, org["admin"]
    by = _uid(postgres_url, "admin@example.com")
    olive, auth = _register(c, "olive@example.com")  # no seat: "My agents" are her own
    _seat_group(c, admin, olive, "org_agent:list", "org_agent:create")
    _switch(postgres_url, "person", olive, True, by)
    buddies.ensure_buddies()
    assert _buddy(postgres_url, olive) is not None
    assert wait_until(lambda: c.get("/api/org/agents", headers=auth).status_code == 200)
    made = c.post("/api/org/agents", json={"title": "Receipts"}, headers=auth)
    assert made.status_code == 201, made.text
    listed = c.get("/api/org/agents", headers=auth).json()["items"]
    assert [a["title"] for a in listed] == ["Receipts"]  # her own agent, not her buddy

