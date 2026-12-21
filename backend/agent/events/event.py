"""The event envelope, and the contract every bus implements.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Data in the body, enforced at
delivery") and docs/decisions/CRADLE-DECISIONS.md #4.

An event is a **header** of platform facts — what was called, by whom, for whom,
on what, with what outcome — and a **body** holding the capability's return
value as the caller saw it, already projected for the caller's permissions.

The body is safe to carry only because of what happens on delivery: the bus
re-checks every subscriber's *current* permissions for every event and hands
each one its own copy, skipped or stripped as their permissions demand (see
``delivery.py``). Nothing reads an event's body without passing through that
step — which is why the body is never logged and ``failure`` in the header is an
exception's class name, never its message: messages quote data, and a header is
delivered to anyone permitted the capability.
"""

from __future__ import annotations

import dataclasses
import json
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from agent.events.delivery import Subscription

Outcome = Literal["succeeded", "failed"]

OUTCOMES: tuple[Outcome, ...] = ("succeeded", "failed")

#: Bumped when the envelope changes shape, so a consumer reading a stream written
#: by another version can tell rather than misparse.
SCHEMA = "cradle.event/1"


def event_key(capability: str, outcome: Outcome) -> str:
    """``employee:read`` + ``succeeded`` -> ``employee.read.succeeded``.

    The one place the naming rule lives, shared by emission and by the registry
    that catalogs every event the system can emit — so the catalog cannot list a
    key that emission never produces.
    """
    return f"{capability.replace(':', '.')}.{outcome}"


def capability_of_key(key: str) -> str | None:
    """``employee.read.succeeded`` -> ``employee:read``; None if not an event key."""
    parts = key.split(".")
    if len(parts) != 3 or parts[2] not in OUTCOMES or not all(parts):
        return None
    return f"{parts[0]}:{parts[1]}"


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return str(uuid.uuid4())


@dataclass(frozen=True)
class Actor:
    """Who called. ``acting_for`` is the owner when an agent acts — the audit
    trail needs both, because the human answers for what the agent did."""

    id: str
    kind: str
    acting_for: str
    #: The person an agent acted for — the Screen Assistant answering someone
    #: (CRADLE-DECISIONS.md #104); None otherwise.
    on_behalf_of: str | None = None


@dataclass(frozen=True)
class EntityRef:
    """What the call was about: the capability's resource, and the id declared
    with ``entity=`` or ``entity_from_result=`` — None for lists and reports."""

    type: str
    id: str | None = None


@dataclass(frozen=True)
class Header:
    """Platform facts, identical in shape for every event.

    ``id`` is fixed at emission and survives redelivery, which is what lets a
    subscriber be idempotent: every bus delivers at least once.
    """

    capability: str
    outcome: Outcome
    actor: Actor
    entity: EntityRef
    source: str
    tenant_id: str | None = None
    correlation_id: str | None = None
    failure: str | None = None
    id: str = field(default_factory=_new_id)
    occurred_at: datetime = field(default_factory=_now)
    schema: str = SCHEMA

    @property
    def type(self) -> str:
        return event_key(self.capability, self.outcome)


@dataclass(frozen=True)
class Event:
    """A header and a JSON-compatible body (see ``body.py`` for what that means)."""

    header: Header
    body: Any = None

    @property
    def key(self) -> str:
        return self.header.type

    def with_body(self, body: Any) -> Event:
        """This event with another body — how delivery hands each subscriber its
        own copy without touching the one every other subscriber reads."""
        return dataclasses.replace(self, body=body)

    def to_json(self) -> str:
        header = asdict(self.header)
        header["occurred_at"] = self.header.occurred_at.isoformat()
        header["type"] = self.header.type
        return json.dumps({"header": header, "body": self.body}, sort_keys=True)

    @classmethod
    def from_json(cls, raw: str) -> Event:
        """Parse a serialized event. Raises ``ValueError``/``TypeError``/``KeyError``
        on anything malformed — the bus decides what a bad message costs."""
        payload = json.loads(raw)
        if not isinstance(payload, dict) or not isinstance(payload.get("header"), dict):
            raise ValueError("event payload has no header object")
        header = dict(payload["header"])
        if header.get("schema") != SCHEMA:
            raise ValueError(f"unsupported event schema {header.get('schema')!r}")
        if header.get("outcome") not in OUTCOMES:
            raise ValueError(f"unknown outcome {header.get('outcome')!r}")
        header.pop("type", None)  # derived, never trusted from the wire
        header["actor"] = Actor(**header["actor"])
        header["entity"] = EntityRef(**header["entity"])
        header["occurred_at"] = datetime.fromisoformat(header["occurred_at"])
        return cls(header=Header(**header), body=payload.get("body"))


Subscriber = Callable[[Event], None]


@dataclass(frozen=True)
class DeliveryPolicy:
    """How hard a bus tries before giving up on one event for one subscriber.

    Both buses redeliver on subscriber failure. If only Redis did, no development
    environment would ever exercise the idempotency requirement at-least-once
    delivery imposes, and the bug would surface first in production.

    After ``max_attempts`` the event is dropped for that subscriber and logged at
    error — a poison event must not wedge every event behind it.
    """

    max_attempts: int = 5
    retry_delay: float = 0.5


class EventBus(Protocol):
    """Where emitted events go. In-memory by default, Redis Streams when configured.

    ``publish`` never blocks and never raises into the caller: it hands the event
    to a bounded queue drained in the background. A slow or unreachable
    subscriber must not slow the capability that emitted, and must never fail it.
    """

    name: str

    def publish(self, event: Event) -> None: ...

    def subscribe(self, subscription: Subscription) -> None:
        """Register a subscription, refusing one its owner is not
        entitled to. Every delivery to it then passes the owner's current
        permissions — see ``delivery.DeliveryGate``.

        The subscription's name identifies it across restarts — on Redis it is
        the consumer group, so a restarted process resumes where it left off.
        """
        ...

    def start(self) -> None: ...

    def close(self, timeout: float = 5.0) -> None: ...
