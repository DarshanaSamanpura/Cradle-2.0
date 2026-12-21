"""Which business events an agent seat works on — declared by its manager.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §3 and CRADLE-DECISIONS.md #24, #32.

An agent never subscribes itself: what wakes a seat is part of the
organization's design, set by the person who answers for it, recorded like a
delegation and shown on the seat page. A subscription is refused when declared
if the seat could not hear the event (§2); the seat runtime checks again on
every event, through the delivery gate, so a seat that later loses its read
capability simply stops being woken.

A filter narrows a subscription to some of its events — ``body.total > 10000``
— with the sentence the manager approved it as. Unsubscribing retires the row;
the history of what a seat worked on stays.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, requires
from agent.authz.conditions import InvalidCondition, validate_filter
from agent.authz.decisions import resolve_subject
from agent.authz.permissions import Permissions
from agent.events.delivery import hears
from agent.events.event import capability_of_key
from agent.seats import buddies, screen_assistant
from agent.services.agent_seats._manage import managed_agent_seat
from agent.services.authz_admin._shared import require_human
from agent.services.errors import Conflict, Invalid, NotFound, Refused
from agent.transactions import connection, transactional


def _checked_filter(filter_: str | None, description: str | None) -> tuple[str | None, str | None]:
    if filter_ is None:
        return None, None
    if not description or not description.strip():
        raise Invalid("a filter needs the plain-language sentence it was approved as")
    try:
        return validate_filter(filter_), description.strip()
    except InvalidCondition as err:
        raise Invalid(f"the filter cannot be used: {err}") from None


def _checked_pile(pile: str | None, stuck_after_hours: int | None) -> None:
    from agent.seats.piles import known_piles

    if pile is not None and pile not in known_piles():
        raise Invalid(f"no such pile: {pile} — piles are declared in code with @pile")
    if stuck_after_hours is not None and (pile is None or stuck_after_hours < 1):
        raise Invalid("a stuck deadline needs a pile, and at least one hour")


def _require_event(cur: Any, event_key: str) -> str:
    capability = capability_of_key(event_key)
    cur.execute("SELECT 1 FROM system_events WHERE key = %s AND retired_at IS NULL", (event_key,))
    if capability is None or cur.fetchone() is None:
        raise NotFound("event type", event_key)
    return capability


@requires("org_agent:subscribe", risk="write", entity="seat_id",
          audit_fields=("event_key", "filter"))
@transactional
def subscribe(principal: Principal, seat_id: str, event_key: str, filter: str | None = None,
              filter_description: str | None = None, pile: str | None = None,
              stuck_after_hours: int | None = None) -> dict[str, Any]:
    """Have an agent seat you manage work on ``event_key`` — optionally only on
    events its ``filter`` passes, and with a ``pile`` the sweep checks for what
    events missed, raising an item when a case waits there longer than
    ``stuck_after_hours``. The seat must be able to hear the event."""
    require_human(principal)
    expression, sentence = _checked_filter(filter, filter_description)
    _checked_pile(pile, stuck_after_hours)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "subscribe this agent seat")
        screen_assistant.refuse(cur, row["id"], "subscribe it to events")
        buddies.refuse(cur, row["id"], "subscribe it to events")
        capability = _require_event(cur, event_key)
        seat_permissions = resolve_subject(connection(), str(row["id"]))
        if not hears(seat_permissions, capability, event_key.rsplit(".", 1)[-1]):
            raise Refused(f"this seat could not hear {event_key}: delegate it a read "
                          f"capability on {capability.split(':', 1)[0]} first")
        cur.execute(
            "INSERT INTO seat_subscriptions (seat_id, event_key, filter, filter_description, "
            "pile, stuck_after_hours, declared_by) VALUES (%s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT DO NOTHING RETURNING id",
            (row["id"], event_key, expression, sentence, pile, stuck_after_hours,
             uuid.UUID(principal.id)),
        )
        created = cur.fetchone()
        if created is None:
            raise Conflict(f"this seat already works on {event_key}")
    return {"id": str(created["id"]), "seat_id": seat_id, "event_key": event_key,
            "filter": expression, "filter_description": sentence, "pile": pile,
            "stuck_after_hours": stuck_after_hours}


@requires("org_agent:unsubscribe", risk="write", entity="seat_id", audit_fields=("event_key",))
@transactional
def unsubscribe(principal: Principal, seat_id: str, event_key: str) -> dict[str, Any]:
    """Stop an agent seat you manage working on ``event_key``."""
    require_human(principal)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "unsubscribe this agent seat")
        cur.execute("UPDATE seat_subscriptions SET retired_at = now(), retired_by = %s "
                    "WHERE seat_id = %s AND event_key = %s AND retired_at IS NULL RETURNING id",
                    (uuid.UUID(principal.id), row["id"], event_key))
        if cur.fetchone() is None:
            raise NotFound("subscription", event_key)
    return {"seat_id": seat_id, "event_key": event_key}


def _subscription_rows(cur: Any, seat: uuid.UUID) -> list[dict[str, Any]]:
    """A seat's live subscriptions — for the agent seat page."""
    cur.execute("SELECT event_key, filter, filter_description, pile, stuck_after_hours "
                "FROM seat_subscriptions "
                "WHERE seat_id = %s AND retired_at IS NULL ORDER BY event_key", (seat,))
    return [dict(r) for r in cur.fetchall()]


def _subscribable(cur: Any, permissions: Permissions, subscribed: set[str]) -> list[str]:
    """The live event types a seat with ``permissions`` could subscribe to now —
    the same ``hears`` test ``subscribe`` applies, which still checks again."""
    cur.execute("SELECT key FROM system_events WHERE retired_at IS NULL ORDER BY key")
    keys = [r["key"] for r in cur.fetchall()]
    return [key for key in keys if key not in subscribed
            and (capability := capability_of_key(key)) is not None
            and hears(permissions, capability, key.rsplit(".", 1)[-1])]


def _event_descriptions(cur: Any, keys: list[str]) -> dict[str, str]:
    """What each event means, from the catalogue — for a form that offers events
    to someone who cannot read the admin event pages."""
    if not keys:
        return {}
    cur.execute("SELECT key, description FROM system_events WHERE key = ANY(%s)", (keys,))
    known = {r["key"]: r["description"] for r in cur.fetchall() if r["description"]}
    return {key: known.get(key) or _plain(key) for key in keys}


def _plain(event_key: str) -> str:
    """Words for an event whose catalogue entry has none: ``When invoice:match succeeds``."""
    resource, action, outcome = (event_key.split(".") + ["", "", ""])[:3]
    return f"When {resource}:{action} {'succeeds' if outcome == 'succeeded' else 'fails'}"

