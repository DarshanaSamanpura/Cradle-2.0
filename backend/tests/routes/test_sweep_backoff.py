"""Back-off for pile cases that keep producing nothing (CRADLE-DECISIONS.md #91).
AP Payment Preparation works under Alice. A sweep run that writes nothing makes
the sweep leave its case alone twice as long next time; a write, or an event
about the case, starts the count over. The stuck alarm is untouched by it."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import pytest

from agent.seats import claims
from agent.seats.runtime import SeatRuntime, SeatWork, Wake, install_handler
from agent.seats.sweep import Backoff, _left_alone
from tests.routes.test_authz_routes import _sql

CASE = "example_invoice:42"
HOURLY = Backoff(60, 24 * 60)


def _idle(_work: SeatWork) -> None:
    return None


def _writes(work: SeatWork) -> None:
    assert work.call("prepare_payment_run", total=10).ok


@pytest.fixture
def runtime(inbox_org: dict[str, Any]) -> Iterator[SeatRuntime]:
    yield SeatRuntime(inbox_org["adapter"], cast(Any, None), workers=0)
    install_handler(None)


def _run(runtime: SeatRuntime, org: dict[str, Any], key: str, handler: Any) -> None:
    install_handler(handler)
    seat = org["payments"]
    assert runtime.process(Wake(seat["id"], seat["agent_id"], key, CASE, "42"))


def _quiet_runs(url: str, seat: str) -> int:
    [row] = _sql(url, "SELECT quiet_runs FROM work_claims WHERE seat_id = %s AND case_ref = %s",
                 seat, CASE)
    return int(row["quiet_runs"])


def _finished_ago(url: str, seat: str, minutes: int) -> None:
    _sql(url, "UPDATE work_claims SET finished_at = now() - make_interval(mins => %s) "
         "WHERE seat_id = %s AND case_ref = %s RETURNING 1", minutes, seat, CASE)


def _alone(seat: str, backoff: Backoff = HOURLY) -> bool:
    return CASE in _left_alone(seat, [CASE], backoff)[0]


def test_quiet_sweep_runs_count_and_a_write_or_an_event_starts_over(
    inbox_org: dict[str, Any], runtime: SeatRuntime, postgres_url: str,
) -> None:
    seat = inbox_org["payments"]["id"]
    for _ in range(3):
        _run(runtime, inbox_org, "sweep:example_invoice:matched", _idle)
    assert _quiet_runs(postgres_url, seat) == 3

    _run(runtime, inbox_org, "schedule.due", _idle)  # a schedule says nothing about the case
    assert _quiet_runs(postgres_url, seat) == 3
    _run(runtime, inbox_org, "sweep:example_invoice:matched", _writes)
    assert _quiet_runs(postgres_url, seat) == 0

    _run(runtime, inbox_org, "sweep:example_invoice:matched", _idle)
    _run(runtime, inbox_org, "example_invoice.match.succeeded", _idle)
    assert _quiet_runs(postgres_url, seat) == 0


def test_the_window_doubles_with_each_quiet_run_up_to_the_cap(
    inbox_org: dict[str, Any], postgres_url: str,
) -> None:
    seat = inbox_org["payments"]["id"]

    def released(quiet: bool | None) -> None:
        assert claims.claim(seat, CASE, "t", 5)
        claims.release(seat, CASE, "t", quiet)

    released(None)
    _finished_ago(postgres_url, seat, 61)
    assert not _alone(seat)  # no quiet run yet: the plain back-off

    released(True)
    _finished_ago(postgres_url, seat, 90)
    assert _alone(seat)  # one quiet run: 120 minutes
    _finished_ago(postgres_url, seat, 121)
    assert not _alone(seat)

    for _ in range(5):
        released(True)  # six quiet runs: 60 × 64 minutes, capped at a day
    _finished_ago(postgres_url, seat, 23 * 60)
    assert _alone(seat)
    _finished_ago(postgres_url, seat, 24 * 60 + 1)
    assert not _alone(seat)

    released(False)
    _finished_ago(postgres_url, seat, 61)
    assert not _alone(seat)


def test_no_backoff_still_means_no_backoff(inbox_org: dict[str, Any], postgres_url: str) -> None:
    seat = inbox_org["payments"]["id"]
    for _ in range(3):
        assert claims.claim(seat, CASE, "t", 5)
        claims.release(seat, CASE, "t", True)
    _finished_ago(postgres_url, seat, 1)
    assert not _alone(seat, Backoff(0, 24 * 60))
