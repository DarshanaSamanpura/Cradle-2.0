"""Choosing the event bus from configuration.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Selecting the implementation").

The same shape as ``make_handler`` in ``agent/chat.py``: settings in, the right
implementation out, with the heavier dependency imported only on the branch that
needs it — so the default in-memory bus never imports ``redis``, and ``make dev``
still needs nothing but Python.
"""

from __future__ import annotations

from agent.events.delivery import DeliveryGate, PermissionResolver
from agent.events.event import EventBus
from agent.events.memory import InMemoryEventBus
from agent.settings import Settings


def make_event_bus(settings: Settings, resolver: PermissionResolver | None = None) -> EventBus:
    """``EVENT_BUS=memory`` (default) or ``EVENT_BUS=redis``, which needs ``REDIS_URL``.

    ``resolver`` is how delivery reads a subscriber's current permissions. Without
    one — single-fabric mode, which has no database — only system subscribers can
    exist, and a principal's subscription is refused.
    """
    gate = DeliveryGate(resolver)
    if settings.event_bus == "redis":
        if not settings.redis_url.strip():
            raise ValueError(
                "EVENT_BUS=redis but REDIS_URL is not set — see backend/.env.example"
            )
        from agent.events.redis_streams import RedisStreamsEventBus

        return RedisStreamsEventBus.from_url(
            settings.redis_url, maxlen=settings.event_bus_maxlen, gate=gate
        )
    return InMemoryEventBus(maxlen=settings.event_bus_maxlen, gate=gate)
