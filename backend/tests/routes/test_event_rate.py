"""A limit on how fast one agent seat raises events, and the breaker behind it
(CRADLE-DECISIONS.md #93). AP Payment Preparation under Alice loops on a write;
the limit is 3 a minute and the breaker trips on the second refused minute."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz import event_rate
from agent.seats import control
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_budgets_and_facts import _items


class _Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Clock]:
    clock = _Clock()
    monkeypatch.setattr(event_rate, "_clock", clock)
    event_rate.configure(event_rate.Limits(per_minute=3, breaker=2))
    yield clock
    event_rate.configure(event_rate.Limits())


def _prepare(org: dict[str, Any]) -> Any:
    adapter: AgentAdapter = org["adapter"]
    return adapter.call(adapter.principal(org["payments"]["agent_id"]), "prepare_payment_run",
                        {"total": 10})


def test_past_the_limit_a_write_is_refused_and_the_owner_told_once(
    per_user_client: TestClient, inbox_org: dict[str, Any], clock: _Clock,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    assert all(_prepare(inbox_org).ok for _ in range(3))
    refused = [_prepare(inbox_org) for _ in range(2)]
    assert {(r.ok, r.error) for r in refused} == {(False, "sent_to_owner")}
    assert "faster than the limit of 3 a minute" in (refused[0].detail or "")
    assert [i["title"] for i in _items(c, alice) if i["kind"] == "budget"] == [
        "raising events faster than the limit of 3 a minute — finish this run and wait"]

    clock.now += 61  # a new minute: the seat may write again
    assert _prepare(inbox_org).ok
    assert control.stopped(inbox_org["payments"]["id"]) is None  # one refused minute only


def test_the_breaker_stops_the_seat_until_a_person_resumes_it(
    per_user_client: TestClient, inbox_org: dict[str, Any], clock: _Clock,
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    for _ in range(2):  # two minutes, each over the limit
        for _ in range(4):
            _prepare(inbox_org)
        clock.now += 61

    stop = control.stopped(seat["id"])
    assert stop is not None and (stop.scope, stop.by) == ("seat", None)
    assert "faster than its limit (3 a minute) in 2 separate minutes" in stop.reason
    assert (_prepare(inbox_org).error) == "stopped"
    assert any(i["title"].startswith("stopped by Cradle: it raised events faster")
               for i in _items(c, alice))
    assert control.stopped(inbox_org["chasing"]["id"]) is None  # another seat runs on

    assert c.post(f"/api/org/agents/{seat['id']}/resume", headers=alice).status_code == 200
    assert _prepare(inbox_org).ok


def test_each_seat_has_its_own_count(clock: _Clock) -> None:
    for _ in range(3):
        assert event_rate.admit("seat-a").admitted
    assert not event_rate.admit("seat-a").admitted
    assert event_rate.admit("seat-b").admitted


def test_no_limit_means_no_limit(clock: _Clock) -> None:
    event_rate.configure(event_rate.Limits(per_minute=0, breaker=2))
    assert all(event_rate.admit("seat-a").admitted for _ in range(100))
