"""Firing schedules — agent/seats/schedules.py (CRADLE-DECISIONS.md #55).

The fixture AP chart's AP Chasing agent seat, under Alice. The app's own job
runner is off here, so each test fires schedules itself and nothing races it.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.seats import claims
from agent.seats.runtime import SeatRuntime, SeatWork, Wake, install_handler
from agent.seats.schedules import SCHEDULE_DUE, fire_due, scheduled_work
from agent.services import org_schedules
from agent.settings import Settings
from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _sql
from tests.routes.test_org_chart_routes import _until


@pytest.fixture
def per_user_settings(per_user_settings: Settings) -> Settings:
    return per_user_settings.model_copy(update={"jobs_interval_seconds": 0})


class Recorder:
    """A seat handler that records each run and makes the calls it is told to."""

    def __init__(self) -> None:
        self.runs: list[SeatWork] = []
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.results: list[Any] = []

    def __call__(self, work: SeatWork) -> None:
        self.runs.append(work)
        for tool, args in self.calls:
            self.results.append(work.call(tool, **args))


@pytest.fixture
def recorder() -> Iterator[Recorder]:
    r = Recorder()
    install_handler(r)
    yield r
    install_handler(None)


@pytest.fixture
def chasing(per_user_client: TestClient, inbox_org: dict[str, Any],
            monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    runtime: SeatRuntime = per_user_client.app.state.seat_runtime  # type: ignore[attr-defined]
    monkeypatch.setattr(runtime, "_adapter", inbox_org["adapter"])  # offers the fixture tools
    agent = inbox_org["adapter"].principal(inbox_org["chasing"]["agent_id"])
    return {**inbox_org, "runtime": runtime, "agent": agent, "seat": inbox_org["chasing"]["id"]}


def _schedule(ctx: dict[str, Any], rule: str | None = "FREQ=DAILY;BYHOUR=10",
              at: str | None = None) -> str:
    made = org_schedules.create_schedule(ctx["agent"], ctx["seat"], org_schedules.ScheduleSpec(
        instruction="Chase acme about invoice 4471", rrule=rule, at=at, timezone="Asia/Colombo"))
    return str(made["id"])


def _due(url: str, schedule: str, ago: str = "1 minute") -> None:
    _sql(url, f"UPDATE schedules SET next_run_at = now() - interval '{ago}' WHERE id = %s",  # nosec B608 — test literal
         schedule)


def _row(url: str, schedule: str) -> dict[str, Any]:
    return _sql(url, "SELECT next_run_at, last_run_at FROM schedules WHERE id = %s", schedule)[0]


def test_a_due_schedule_wakes_its_agent_once_with_the_instruction(
        chasing: dict[str, Any], recorder: Recorder, postgres_url: str) -> None:
    sid = _schedule(chasing)
    assert fire_due(chasing["runtime"]) == 0  # not due yet
    _due(postgres_url, sid)
    assert fire_due(chasing["runtime"]) == 1
    assert wait_until(lambda: len(recorder.runs) == 1)
    wake = recorder.runs[0].wake
    assert (wake.event_key, wake.case_ref, wake.entity_id) == (
        SCHEDULE_DUE, f"org_schedule:{sid}", sid)
    work = scheduled_work(chasing["seat"], sid)
    assert work is not None and work.instruction == "Chase acme about invoice 4471"
    row = _row(postgres_url, sid)
    assert row["last_run_at"] is not None and row["next_run_at"] > row["last_run_at"]
    assert fire_due(chasing["runtime"]) == 0  # moved on to tomorrow


def test_two_backends_ticking_at_once_fire_it_once(
        chasing: dict[str, Any], recorder: Recorder, postgres_url: str) -> None:
    sid = _schedule(chasing)
    _due(postgres_url, sid)
    woke: list[int] = []
    start = threading.Barrier(4)

    def tick() -> None:
        start.wait()
        woke.append(fire_due(chasing["runtime"]))

    threads = [threading.Thread(target=tick) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(woke) == [0, 0, 0, 1]
    assert wait_until(lambda: len(recorder.runs) == 1)


def test_a_missed_week_fires_once_and_moves_past_now(
        chasing: dict[str, Any], recorder: Recorder, postgres_url: str) -> None:
    sid = _schedule(chasing)
    _due(postgres_url, sid, ago="7 days")
    assert fire_due(chasing["runtime"]) == 1
    assert fire_due(chasing["runtime"]) == 0
    assert _sql(postgres_url, "SELECT next_run_at > now() AS future FROM schedules "
                              "WHERE id = %s", sid)[0]["future"]


def test_a_one_off_runs_once_then_is_spent(
        chasing: dict[str, Any], recorder: Recorder, postgres_url: str) -> None:
    sid = _schedule(chasing, rule=None, at="2099-01-01T16:00")
    _due(postgres_url, sid)
    assert fire_due(chasing["runtime"]) == 1
    assert _row(postgres_url, sid)["next_run_at"] is None
    assert org_schedules.list_schedules(chasing["agent"], chasing["seat"])["items"][0]["next_runs"] == []


def test_a_run_still_going_blocks_the_next_occurrence(
        chasing: dict[str, Any], recorder: Recorder) -> None:
    sid = _schedule(chasing)
    case = f"org_schedule:{sid}"
    assert claims.claim(chasing["seat"], case, "earlier-run", 15)
    wake = Wake(chasing["seat"], chasing["chasing"]["agent_id"], SCHEDULE_DUE, case, sid)
    assert chasing["runtime"].process(wake) is False
    assert recorder.runs == []


def test_deleted_schedules_and_retired_seats_never_fire(
        per_user_client: TestClient, chasing: dict[str, Any], recorder: Recorder,
        postgres_url: str) -> None:
    gone, retired = _schedule(chasing), _schedule(chasing, rule="FREQ=DAILY;BYHOUR=11")
    org_schedules.delete_schedule(chasing["agent"], chasing["seat"], gone)
    _due(postgres_url, gone)
    _due(postgres_url, retired)
    _sql(postgres_url, "UPDATE positions SET retired_at = now() WHERE id = %s", chasing["seat"])
    assert fire_due(chasing["runtime"]) == 0
    assert scheduled_work(chasing["seat"], gone) is None


def test_a_deleted_schedule_is_not_run_by_the_reference_handler(chasing: dict[str, Any]) -> None:
    from agent.runtime.seat_handler import _message

    sid = _schedule(chasing)
    wake = Wake(chasing["seat"], chasing["chasing"]["agent_id"], SCHEDULE_DUE,
                f"org_schedule:{sid}", sid)
    message = _message(wake)
    assert message is not None and "Chase acme about invoice 4471" in message
    assert "waits for your owner's approval" in message
    org_schedules.delete_schedule(chasing["agent"], chasing["seat"], sid)
    assert _message(wake) is None


def test_each_external_call_of_a_run_is_its_own_inbox_item(
        per_user_client: TestClient, chasing: dict[str, Any], recorder: Recorder,
        postgres_url: str) -> None:
    recorder.calls = [("send_supplier_message", {"supplier": "acme", "text": "Invoice 4471?"}),
                      ("send_supplier_message", {"supplier": "globex", "text": "Invoice 88?"})]
    _due(postgres_url, _schedule(chasing))
    fire_due(chasing["runtime"])
    assert wait_until(lambda: len(recorder.results) == 2)
    assert [r.error for r in recorder.results] == ["sent_to_owner", "sent_to_owner"]
    items = per_user_client.get("/api/inbox", headers=chasing["people"]["alice"]).json()["items"]
    assert len({i["id"] for i in items if i["kind"] == "confirmation"}) == 2


def test_a_run_acts_with_todays_authority_not_that_at_creation(
        per_user_client: TestClient, chasing: dict[str, Any], recorder: Recorder,
        postgres_url: str) -> None:
    sid = _schedule(chasing)  # created while the seat may message suppliers
    alice = chasing["people"]["alice"]
    revoked = per_user_client.delete(
        f"/api/org/agents/{chasing['seat']}/delegations/example_supplier_message:send", headers=alice)
    assert revoked.status_code == 204, revoked.text
    adapter = chasing["adapter"]
    _until(lambda: "example_supplier_message:send" not in adapter.principal(
        chasing["chasing"]["agent_id"]).permissions.capabilities)  # type: ignore[union-attr]
    recorder.calls = [("send_supplier_message", {"supplier": "acme", "text": "hi"})]
    _due(postgres_url, sid)
    fire_due(chasing["runtime"])
    assert wait_until(lambda: len(recorder.results) == 1)
    assert recorder.results[0].error == "not_permitted"


def test_a_full_queue_drops_the_run_and_the_next_occurrence_still_comes(
        chasing: dict[str, Any], postgres_url: str) -> None:
    sid = _schedule(chasing)
    full = SeatRuntime(chasing["adapter"], chasing["runtime"]._gate, workers=0, queue_size=1)
    full.enqueue(Wake(str(uuid.uuid4()), "x", "k", "c", "e"))
    _due(postgres_url, sid)
    assert fire_due(full) == 0
    assert _sql(postgres_url, "SELECT next_run_at > now() AS future FROM schedules "
                              "WHERE id = %s", sid)[0]["future"]
