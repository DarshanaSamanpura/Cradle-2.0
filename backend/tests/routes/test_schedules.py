"""Schedules as data and capabilities — services/org_schedules/ (CRADLE-DECISIONS.md #55).

The fixture AP chart: Alice manages the AP Payment Preparation and AP Chasing
agent seats; Bob manages neither.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz.decisions import AGENT_SCHEDULING
from agent.services import org_schedules
from agent.services.errors import Invalid, NotFound, Refused
from tests.routes.test_authz_routes import _sql

Headers = dict[str, str]
WEEKLY = {"instruction": "Email me how Colombo did last week",
          "rrule": "FREQ=WEEKLY;BYDAY=MO;BYHOUR=8", "timezone": "Asia/Colombo"}


SCHEDULE_CAPABILITIES = ("org_schedule:create", "org_schedule:list", "org_schedule:update",
                         "org_schedule:delete")


@pytest.fixture
def inbox_org(inbox_org: dict[str, Any], per_user_client: TestClient) -> dict[str, Any]:
    """The shared chart, with people's schedule capabilities on the AP Accountant's
    and Payroll's seats — people hold them through groups; agents implicitly."""
    from tests.events.conftest import wait_until

    c, admin = per_user_client, inbox_org["admin"]
    for group in (inbox_org["groups"]["ap"], inbox_org["groups"]["payroll"]):
        for key in SCHEDULE_CAPABILITIES:
            granted = c.put(f"/api/admin/groups/{group}/capabilities/{key}", headers=admin)
            assert granted.status_code == 204, granted.text
    alice = inbox_org["people"]["alice"]
    assert wait_until(lambda: c.get(_url(inbox_org["payments"]), headers=alice).status_code
                      == 200)
    return inbox_org


def _url(seat: dict[str, Any], schedule: str | None = None) -> str:
    base = f"/api/org/agents/{seat['id']}/schedules"
    return base if schedule is None else f"{base}/{schedule}"


def _create(c: TestClient, auth: Headers, seat: dict[str, Any], **body: Any) -> Any:
    return c.post(_url(seat), json={**WEEKLY, **body}, headers=auth)


def test_a_person_schedules_their_agent_and_sees_the_next_runs(
        per_user_client: TestClient, inbox_org: dict[str, Any]) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    created = _create(c, alice, seat)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["description"] == "every week on Monday at 08:00 (Asia/Colombo)"
    assert body["rrule"] == "FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;BYMINUTE=0"
    assert len(body["next_runs"]) == 3 and all(r.endswith("02:30:00+00:00")
                                                for r in body["next_runs"])
    # The same runs in the schedule's own zone, so nobody converts by hand (#74).
    assert all(r.endswith("08:00:00+05:30") for r in body["next_runs_local"])
    assert len(body["next_runs_local"]) == 3
    assert [s["id"] for s in c.get(_url(seat), headers=alice).json()["items"]] == [body["id"]]


def test_change_and_delete(per_user_client: TestClient, inbox_org: dict[str, Any],
                           postgres_url: str) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    sid = _create(c, alice, seat).json()["id"]
    moved = c.patch(_url(seat, sid), json={"rrule": "FREQ=MONTHLY;BYMONTHDAY=1;BYHOUR=9"},
                    headers=alice).json()
    assert moved["description"].startswith("every month on day 1")
    assert moved["instruction"] == WEEKLY["instruction"]
    zoned = c.patch(_url(seat, sid), json={"timezone": "Europe/London",
                                           "instruction": "Send the statements"},
                    headers=alice).json()
    assert zoned["timezone"] == "Europe/London" and zoned["instruction"] == "Send the statements"

    assert c.delete(_url(seat, sid), headers=alice).status_code == 204
    assert c.get(_url(seat), headers=alice).json()["items"] == []
    assert c.delete(_url(seat, sid), headers=alice).status_code == 404
    kept = _sql(postgres_url, "SELECT deleted_at, next_run_at FROM schedules WHERE id = %s", sid)
    assert kept[0]["deleted_at"] is not None and kept[0]["next_run_at"] is None


def test_a_one_off_reminder(per_user_client: TestClient, inbox_org: dict[str, Any]) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]
    body = _create(c, alice, seat, rrule=None, at="2099-01-01T16:00",
                   instruction="Remind me to call about job 2231").json()
    assert body["at"] == "2099-01-01T10:30:00+00:00" and body["next_runs"] == [body["at"]]


@pytest.mark.parametrize(("change", "reason"), [
    ({"rrule": "FREQ=MINUTELY"}, "by the minute"),
    ({"rrule": "FREQ=HOURLY", "timezone": "UTC"}, None),  # hourly is allowed at 15 minutes
    ({"rrule": None, "at": "2001-01-01T00:00"}, "already passed"),
    ({"timezone": "Nowhere/Land"}, "not a time zone"),
    ({"instruction": "   "}, None),  # refused by the request model first
])
def test_what_cannot_be_scheduled_is_refused_with_the_reason(
        per_user_client: TestClient, inbox_org: dict[str, Any], change: dict[str, Any],
        reason: str | None) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    response = _create(c, alice, inbox_org["payments"], **change)
    if change.get("rrule") == "FREQ=HOURLY":
        assert response.status_code == 201
        return
    assert response.status_code == 422, response.text
    if reason is not None:
        assert reason in response.json()["detail"]


def test_someone_who_does_not_manage_the_seat_is_refused(
        per_user_client: TestClient, inbox_org: dict[str, Any]) -> None:
    c, alice, bob, seat = (per_user_client, inbox_org["people"]["alice"],
                           inbox_org["people"]["bob"], inbox_org["payments"])
    sid = _create(c, alice, seat).json()["id"]
    assert _create(c, bob, seat).status_code == 403
    assert c.get(_url(seat), headers=bob).status_code == 403
    assert c.delete(_url(seat, sid), headers=bob).status_code == 403
    nowhere = {"id": "00000000-0000-0000-0000-00000000abcd"}
    assert _create(c, alice, nowhere).status_code == 404


def test_every_agent_manages_its_own_schedules_with_nothing_delegated(
        per_user_client: TestClient, inbox_org: dict[str, Any]) -> None:
    adapter, chasing, payments = inbox_org["adapter"], inbox_org["chasing"], inbox_org["payments"]
    agent = adapter.principal(chasing["agent_id"])
    assert AGENT_SCHEDULING <= agent.permissions.capabilities  # type: ignore[union-attr]

    spec = org_schedules.ScheduleSpec(instruction="Chase unpaid invoices",
                                      rrule="FREQ=DAILY;BYHOUR=10", timezone="Asia/Colombo")
    mine = org_schedules.create_schedule(agent, chasing["id"], spec)
    assert [s["id"] for s in org_schedules.list_schedules(agent, chasing["id"])["items"]] == [mine["id"]]
    changed = org_schedules.update_schedule(agent, chasing["id"], mine["id"],
                                            org_schedules.ScheduleChanges(rrule="FREQ=DAILY;BYHOUR=11"))
    assert "11:00" in changed["description"]

    with pytest.raises(Refused, match="only its own schedules"):
        org_schedules.create_schedule(agent, payments["id"], spec)
    with pytest.raises(Refused, match="only its own schedules"):
        org_schedules.list_schedules(agent, payments["id"])["items"]

    alice = inbox_org["people"]["alice"]  # its person sees and can delete it
    assert [s["id"] for s in per_user_client.get(_url(chasing), headers=alice).json()["items"]] == [
        mine["id"]]
    assert per_user_client.delete(_url(chasing, mine["id"]), headers=alice).status_code == 204
    with pytest.raises(NotFound):
        org_schedules.delete_schedule(agent, chasing["id"], mine["id"])


def test_at_most_so_many_schedules_per_seat(inbox_org: dict[str, Any]) -> None:
    adapter, chasing = inbox_org["adapter"], inbox_org["chasing"]
    agent = adapter.principal(chasing["agent_id"])
    org_schedules.configure(org_schedules.Limits(max_per_seat=2))
    try:
        for hour in (8, 9):
            org_schedules.create_schedule(agent, chasing["id"], org_schedules.ScheduleSpec(
                instruction="x", rrule=f"FREQ=DAILY;BYHOUR={hour}"))
        with pytest.raises(Refused, match="already has 2 schedules"):
            org_schedules.create_schedule(agent, chasing["id"], org_schedules.ScheduleSpec(
                instruction="x", rrule="FREQ=DAILY;BYHOUR=10"))
        with pytest.raises(Invalid, match="2000 characters"):
            org_schedules.update_schedule(
                agent, chasing["id"], org_schedules.list_schedules(agent, chasing["id"])["items"][0]["id"],
                org_schedules.ScheduleChanges(instruction="  "))
    finally:
        org_schedules.configure(org_schedules.Limits())


def test_the_default_time_zone_comes_from_settings(inbox_org: dict[str, Any]) -> None:
    agent = inbox_org["adapter"].principal(inbox_org["chasing"]["agent_id"])
    org_schedules.configure(org_schedules.Limits(default_timezone="Asia/Colombo"))
    try:
        made = org_schedules.create_schedule(agent, inbox_org["chasing"]["id"],
                                             org_schedules.ScheduleSpec(instruction="x",
                                                                        rrule="FREQ=DAILY;BYHOUR=8"))
        assert made["timezone"] == "Asia/Colombo"
    finally:
        org_schedules.configure(org_schedules.Limits())


def test_each_change_is_audited_with_what_it_set(per_user_client: TestClient,
                                                 inbox_org: dict[str, Any],
                                                 postgres_url: str) -> None:
    from tests.events.conftest import wait_until

    _create(per_user_client, inbox_org["people"]["alice"], inbox_org["payments"])
    assert wait_until(lambda: _sql(postgres_url, "SELECT details FROM audit_log "
                                                 "WHERE capability = 'org_schedule:create'"))
    details = _sql(postgres_url, "SELECT details FROM audit_log "
                                 "WHERE capability = 'org_schedule:create'")[0]["details"]
    assert details["timezone"] == "Asia/Colombo" and details["instruction"] == WEEKLY["instruction"]
