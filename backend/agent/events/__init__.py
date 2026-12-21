"""Events — every capability call, published on success and on failure.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 (The event bus).

    services/  ──emit──▶  EventBus  ──▶  DeliveryGate  ──┬──▶  audit (system owner)
    (@requires)          (memory |       per subscription ├──▶  Buddy subscriptions
                          Redis)         levels 1–4       └──▶  future consumers

``@requires`` emits automatically and ``@transactional`` holds events until
commit; nothing here needs calling from a capability. Events carry the caller's
return value, so every delivery re-checks the subscriber's current permissions —
see ``delivery``.
"""

from __future__ import annotations

from agent.events.audit import (
    AuditRecord,
    AuditSink,
    AuditTransformer,
    PostgresAuditSink,
    audit_subscriber,
    make_audit_sink,
)
from agent.events.delivery import (
    DeliveryGate,
    PermissionResolver,
    Subscription,
    SubscriptionRefused,
    SystemOwner,
)
from agent.events.emission import install, installed
from agent.events.event import (
    SCHEMA,
    Actor,
    DeliveryPolicy,
    EntityRef,
    Event,
    EventBus,
    Header,
    Outcome,
    Subscriber,
    event_key,
)
from agent.events.factory import make_event_bus
from agent.events.memory import InMemoryEventBus

__all__ = [
    "SCHEMA",
    "Actor",
    "AuditRecord",
    "AuditSink",
    "AuditTransformer",
    "DeliveryGate",
    "DeliveryPolicy",
    "EntityRef",
    "Event",
    "EventBus",
    "Header",
    "InMemoryEventBus",
    "Outcome",
    "PermissionResolver",
    "PostgresAuditSink",
    "Subscriber",
    "Subscription",
    "SubscriptionRefused",
    "SystemOwner",
    "audit_subscriber",
    "event_key",
    "install",
    "installed",
    "make_audit_sink",
    "make_event_bus",
]
