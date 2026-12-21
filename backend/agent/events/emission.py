"""Emitting events from ``@requires`` — the bridge between a call and the bus.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Emission is automatic",
"Durability: direct publish, deliberately", "Transactions are an aspect too").

The same aspect that authorizes also emits, so nothing can be authorized without
being recorded. What this module guarantees about that:

* **Publish after commit, never before.** ``@requires`` emits once the wrapped
  call has returned. Under ``@transactional`` (``agent/transactions.py``) events
  are held until the transaction commits, and on rollback the held *successes*
  are discarded — a phantom event is evidence of something that never happened,
  worse for an audit trail than a gap — while failures are still published,
  since the failure was real.
* **Emission never fails the call.** An event that cannot be built, a body that
  cannot be serialized, a bus that raises — each is logged at error, and the
  capability's own result stands.
* **A lost event is never silent.** Otherwise a broken bus looks exactly like a
  quiet period.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from agent.events import correlation
from agent.events.body import BodyError, to_body
from agent.events.event import Actor, EntityRef, Event, EventBus, Header

log = logging.getLogger(__name__)

_bus: EventBus | None = None

# Events held back by an enclosing transaction. A ContextVar so that concurrent
# requests — threads in FastAPI's pool, or tasks on the loop — each hold their
# own buffer and never flush one another's.
_held: ContextVar[list[Event] | None] = ContextVar("cradle_held_events", default=None)


def install(bus: EventBus | None) -> None:
    """Make ``bus`` the process's event bus. Called once, from the app lifespan."""
    global _bus
    _bus = bus


def installed() -> EventBus | None:
    return _bus


def _publish(event: Event) -> None:
    bus = _bus
    if bus is None:
        log.error("no event bus installed — event %s (%s) lost", event.header.id, event.key)
        return
    try:
        bus.publish(event)
    except Exception:
        log.exception("event bus %r refused event %s (%s) — event lost",
                      getattr(bus, "name", "?"), event.header.id, event.key)


def _release(events: list[Event], outer: list[Event] | None) -> None:
    """Hand events on — to an enclosing block if there is one, else to the bus."""
    if outer is not None:
        outer.extend(events)
        return
    for event in events:
        _publish(event)


@contextmanager
def held_until_commit() -> Iterator[None]:
    """Hold events emitted inside the block until it exits.

    The mechanism under ``@transactional``; service code uses that decorator
    rather than this. Nested blocks defer to the outermost, since only the
    outermost knows whether the transaction finally committed.
    """
    outer = _held.get()
    held: list[Event] = []
    token = _held.set(held)
    try:
        yield
    except BaseException:
        _held.reset(token)
        _release([e for e in held if e.header.outcome == "failed"], outer)
        raise
    _held.reset(token)
    _release(held, outer)


@dataclass(frozen=True)
class Call:
    """What ``@requires`` knows about one finished call."""

    capability: str
    source: str
    principal: Any
    entity_id: str | None = None
    result: Any = None
    error: BaseException | None = None


def _header(call: Call) -> Header:
    """The header, read defensively: a caller that passed something other than a
    ``Principal`` is exactly the call the audit trail most needs to record."""
    principal = call.principal
    actor_id = str(getattr(principal, "id", None) or "unknown")
    tenant = getattr(principal, "tenant_id", None)
    return Header(
        capability=call.capability,
        outcome="failed" if call.error is not None else "succeeded",
        actor=Actor(
            id=actor_id,
            kind=str(getattr(principal, "kind", None) or "unknown"),
            acting_for=str(getattr(principal, "acts_for", None) or actor_id),
            on_behalf_of=getattr(principal, "on_behalf_of", None),
        ),
        entity=EntityRef(type=call.capability.split(":", 1)[0], id=call.entity_id),
        source=call.source,
        tenant_id=None if tenant is None else str(tenant),
        correlation_id=correlation.current(),
        failure=None if call.error is None else type(call.error).__name__,
    )


#: The largest body an event carries. Buses bound how many events they hold, not
#: how big each is, so one capability returning thousands of rows could otherwise
#: fill memory ten thousand times over. A larger body is replaced by a marker:
#: whoever needs the data reads the record by its id, as agents always do.
MAX_BODY_BYTES = 64 * 1024


def _body(call: Call) -> Any:
    if call.error is not None:
        return None
    try:
        body = to_body(call.result)
    except BodyError:
        log.exception("%s returned something that cannot be published — "
                      "emitting an empty body", call.capability)
        return None
    size = len(json.dumps(body, separators=(",", ":")))
    if size > MAX_BODY_BYTES:
        log.warning("%s returned %d bytes — published without its body", call.capability, size)
        return {"omitted": "too large to publish — read the record by its id", "bytes": size}
    return body


def emit(call: Call) -> None:
    """Record one finished call. Never raises."""
    try:
        event = Event(header=_header(call), body=_body(call))
    except Exception:
        log.exception("could not build the event for %s — event lost", call.capability)
        return
    held = _held.get()
    if held is not None:
        held.append(event)
        return
    _publish(event)
