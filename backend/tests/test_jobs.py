"""Tests for agent/jobs.py — the job runner, without a database."""

from __future__ import annotations

import threading

import pytest

from agent.jobs import Job, JobRunner
from tests.events.conftest import wait_until


def test_run_once_runs_every_job_and_survives_a_failing_one() -> None:
    def broken() -> int:
        raise RuntimeError("down")

    runner = JobRunner([Job("broken", broken), Job("fine", lambda: 3)], interval_seconds=60)
    assert runner.run_once() == {"broken": -1, "fine": 3}


def test_the_thread_ticks_until_stopped() -> None:
    ticks = threading.Event()

    def job() -> int:
        ticks.set()
        return 0

    runner = JobRunner([Job("tick", job)], interval_seconds=0.01)
    runner.start()
    try:
        assert wait_until(ticks.is_set)
    finally:
        runner.stop()


def test_an_interval_of_zero_starts_nothing() -> None:
    runner = JobRunner([Job("never", lambda: 1)], interval_seconds=0)
    runner.start()
    runner.stop()  # nothing to join


@pytest.mark.parametrize(("days", "expected"), [(0, False), (365, True)])
def test_audit_retention_runs_only_when_a_period_is_set(days: int, expected: bool) -> None:
    from agent.server import _start_jobs
    from agent.settings import Settings

    settings = Settings(jobs_interval_seconds=0, audit_retention_days=days)
    runner = _start_jobs(settings, object(), None)  # type: ignore[arg-type]
    assert runner is not None
    assert ("audit_retention" in {job.name for job in runner._jobs}) is expected
