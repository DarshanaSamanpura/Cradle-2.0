"""The job runner — periodic work the backend does on its own.

DERIVED FROM docs/reference/INBOX.md §6 ("Deadlines and escalation") and
docs/reference/VIRTUAL-EMPLOYEES.md §5a (sweeps).

One background thread per process, started by the server's lifespan in
per-user mode, running each job every ``JOBS_INTERVAL_SECONDS`` (0 turns it
off). Every replica runs its own runner: jobs make that safe themselves, by
claiming rows with ``FOR UPDATE SKIP LOCKED``, so two replicas never act on the
same row and a slow one never blocks another.

A job is a plain function returning how many things it did. One that raises is
logged and retried on the next tick; it never stops the runner or the other
jobs. Tests call ``run_once`` rather than waiting for the thread.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Job:
    name: str
    run: Callable[[], int]


class JobRunner:
    def __init__(self, jobs: Sequence[Job], interval_seconds: float) -> None:
        self._jobs = tuple(jobs)
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def run_once(self) -> dict[str, int]:
        """Run every job once, now. What each did, by name; -1 for one that failed."""
        done: dict[str, int] = {}
        for job in self._jobs:
            try:
                done[job.name] = job.run()
            except Exception:  # noqa: BLE001 — one failing job must not stop the others
                log.exception("job %s failed — retrying on the next tick", job.name)
                done[job.name] = -1
            else:
                if done[job.name]:
                    log.info("job %s: %d done", job.name, done[job.name])
        return done

    def start(self) -> None:
        if self._interval <= 0 or not self._jobs:
            log.info("job runner off")
            return
        self._thread = threading.Thread(target=self._loop, name="cradle-jobs", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            self.run_once()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
