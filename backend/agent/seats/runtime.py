"""The seat runtime — how a business event becomes an agent's work.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §1, §3, §5, §6 and
CRADLE-DECISIONS.md #24, #32.

**Routing, on the bus's thread — fast, and nothing slow.** The runtime holds one
trusted system subscription per process. For each event it finds the seats
subscribed to it and, for each, runs the **same delivery gate** with that seat's
agent as the owner — so a seat is woken only by events it may hear, and its
filter sees only its own shaped copy. A seat is never woken by its own agent's
actions. What passes becomes a ``Wake`` on a bounded queue; a full queue drops it
and logs, and the record's state — swept later — still says there is work.

**Running, on worker threads — outside any transaction.** A worker claims the
case for the seat (``claims.py``), builds the agent's principal through the tool
adapter, and calls the installed ``SeatHandler`` inside the event's correlation,
so everything the agent does traces back to what woke it. Every action the
agent takes opens its own transaction through the gate; nothing is held while
the model thinks. The claim is released when the run ends, whatever its outcome.

**The handler is a seam.** At startup, when an LLM key is configured and the
project installed none, the server installs Cradle's reference handler
(``agent/runtime/seat_handler.py``): each seat's SDK agent on the seat's own
HippoDb fabric. A project installs its own with ``install_handler``. With no
handler, wake-ups are dropped and logged. Tests install a scripted handler.
"""

from __future__ import annotations

import logging
import queue
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from agent.authz import Principal, compute
from agent.authz.conditions import filter_holds
from agent.events import correlation
from agent.events.delivery import DeliveryGate, Subscription
from agent.events.event import Event
from agent.seats import claims, control, runs
from agent.seats.context import working_on
from agent.seats.routing import Routes, SeatSubscription
from agent.toolkits.adapter import AgentAdapter, AgentUnavailable, ToolResult

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Wake:
    """One seat, one case, and the event that woke it — ids only, never the body:
    the agent reads the record itself."""

    seat_id: str
    agent_id: str
    event_key: str
    case_ref: str
    entity_id: str
    correlation_id: str | None = None


@dataclass
class SeatWork:
    """What a handler gets: the wake-up, the agent acting in its seat, and a way
    to call its tools through the gate."""

    wake: Wake
    principal: Principal
    adapter: AgentAdapter
    renew: Callable[[], bool] = field(default=lambda: True)

    def call(self, tool: str, **arguments: Any) -> ToolResult:
        return self.adapter.call(self.principal, tool, arguments)


class SeatHandler(Protocol):
    def __call__(self, work: SeatWork) -> None: ...


_handler: SeatHandler | None = None


def install_handler(handler: SeatHandler | None) -> None:
    """Install the project's seat handler — or None to stop running agents."""
    global _handler
    _handler = handler


def installed() -> SeatHandler | None:
    """The handler installed now, if any."""
    return _handler


def _event_fields(event: Event) -> dict[str, Any]:
    h = event.header
    return {"capability": h.capability, "outcome": h.outcome, "entity_type": h.entity.type,
            "entity_id": h.entity.id, "actor_kind": h.actor.kind}


def _discard(event: Event) -> None:  # a Subscription needs a handler; the gate never calls it
    return None


class SeatRuntime:
    def __init__(self, adapter: AgentAdapter, gate: DeliveryGate, *, workers: int = 4,
                 queue_size: int = 1000, lease_minutes: int = 15,
                 refresh_seconds: float = 5.0) -> None:
        self._adapter = adapter
        self._gate = gate
        self._workers = workers
        self._lease = lease_minutes
        self.routes = Routes(refresh_seconds)
        self._queue: queue.Queue[Wake | None] = queue.Queue(maxsize=queue_size)
        self._threads: list[threading.Thread] = []

    @property
    def adapter(self) -> AgentAdapter:
        return self._adapter

    # ── Routing (the bus's thread) ──────────────────────────────────

    def on_event(self, event: Event) -> None:
        """The system subscription's handler: queue a wake-up for every seat this
        event is for and may reach."""
        entity_id = event.header.entity.id
        if entity_id is None:
            return  # a list or a report — no case to work on
        for sub in self.routes.for_event(event.key):
            wake = self._route(sub, event, entity_id)
            if wake is not None:
                self.enqueue(wake)

    def _route(self, sub: SeatSubscription, event: Event, entity_id: str) -> Wake | None:
        if event.header.actor.id == sub.agent_id:
            return None  # never woken by its own actions
        try:
            principal = self._adapter.principal(sub.agent_id)
        except AgentUnavailable:
            return None
        copy = self._gate.admit(Subscription(name=f"seat:{sub.seat_id}", owner=principal,
                                             handler=_discard,
                                             event_types=frozenset({event.key})), event)
        if copy is None:
            return None
        if sub.filter is not None and not filter_holds(sub.filter, _event_fields(copy),
                                                       copy.body):
            return None
        return Wake(sub.seat_id, sub.agent_id, event.key,
                    f"{event.header.entity.type}:{entity_id}", entity_id,
                    event.header.correlation_id)

    def enqueue(self, wake: Wake) -> bool:
        try:
            self._queue.put_nowait(wake)
        except queue.Full:
            log.warning("seat queue full — dropped %s for seat %s; the sweep will find it",
                        wake.case_ref, wake.seat_id)
            return False
        return True

    # ── Running (worker threads) ────────────────────────────────────

    def start(self) -> None:
        for n in range(self._workers):
            thread = threading.Thread(target=self._work, name=f"cradle-seat-{n}", daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self, timeout: float = 5.0) -> None:
        for _ in self._threads:
            self._queue.put(None)
        for thread in self._threads:
            thread.join(timeout)
        self._threads.clear()

    def _work(self) -> None:
        while (wake := self._queue.get()) is not None:
            try:
                self.process(wake)
            except Exception:  # noqa: BLE001 — one failing run must not stop the worker
                log.exception("seat %s failed on %s", wake.seat_id, wake.case_ref)

    def process(self, wake: Wake) -> bool:
        """Claim, run the handler, release. True if this call ran the handler."""
        handler = _handler
        if handler is None:
            log.warning("no seat handler installed — %s for seat %s not run",
                        wake.case_ref, wake.seat_id)
            return False
        token = str(uuid.uuid4())
        if not claims.claim(wake.seat_id, wake.case_ref, token, self._lease):
            return False
        meter = runs.start(runs.RunStart(wake.seat_id, runs.trigger_of(wake.event_key),
                                         wake.event_key, wake.case_ref, wake.correlation_id))
        ended = "failed"
        try:
            with (correlation.scope(wake.correlation_id), working_on(wake.case_ref),
                  runs.metering(meter)):
                self._run(handler, wake, meter, lambda: claims.renew(
                    wake.seat_id, wake.case_ref, token, self._lease))
            ended = runs.outcome(meter)
        finally:
            runs.finish(meter, ended)
            claims.release(wake.seat_id, wake.case_ref, token, runs.quiet(meter, ended))
        return True

    def _run(self, handler: SeatHandler, wake: Wake, meter: runs.RunMeter,
             renew: Callable[[], bool]) -> None:
        """Build the agent, check it is not stopped (#92) and its compute budget
        (#90), and run the handler."""
        principal = self._adapter.principal(wake.agent_id)
        meter.principal = principal
        if control.stopped(wake.seat_id) is not None:
            meter.refused_why = "stopped"
            return
        over = compute.exhausted(wake.seat_id, principal.permissions)
        if over is not None:
            runs.refuse_for_compute(meter, over)
            return
        handler(SeatWork(wake, principal, self._adapter, renew=renew))
