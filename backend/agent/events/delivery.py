"""Who may receive an event, and in what shape — enforced inside the bus.

DERIVED FROM docs/reference/AUTHORIZATION.md §7 ("Data in the body, enforced at
delivery") and docs/decisions/CRADLE-DECISIONS.md #4.

Events carry data, so receiving one is an authorization decision exactly like
calling a capability. Two checks make it:

1. **At subscribe time** — levels 1 and 2. A subscription belongs to an owner,
   and one the owner is not entitled to is refused immediately with a reason a
   Buddy can explain.
2. **At every delivery** — levels 1 to 4, against the owner's *current*
   permissions. The first check alone is a snapshot: a principal who loses a
   group next week, a row whose data changes after subscribing, a broad
   subscription whose events carry columns the owner may not see — all of those
   pass at subscribe time and are wrong at delivery time.

**Per subscription, never per event.** Every bus hands each subscription its own
copy — its own Redis consumer group, its own in-memory queue — and
``DeliveryGate.admit`` judges one subscription's copy. Skipping an event for
Alice acknowledges it for Alice only; audit and an entitled HR subscriber still
receive it. Stripping a column builds a new body for that subscriber; the stored
event is never touched.

**In the bus, never in the subscriber.** Both adapters call ``admit`` just
before the handler, so no subscriber can forget it — a check each subscriber had
to remember would be a convention, not a guarantee.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from agent.authz.permissions import Permissions, RowFilter
from agent.authz.principal import Principal
from agent.events.event import Event, Subscriber, capability_of_key

#: Resolves a principal's permissions *now*. Built over the connection pool at
#: startup; absent when there is no app database, in which case only system
#: subscribers can exist.
PermissionResolver = Callable[[Principal], Permissions]

_SKIP = object()


class SubscriptionRefused(Exception):
    """This owner may not subscribe to this. Carries a reason for the Buddy to give."""

    def __init__(self, name: str, reason: str) -> None:
        super().__init__(f"subscription {name!r} refused: {reason}")
        self.name = name
        self.reason = reason


@dataclass(frozen=True)
class SystemOwner:
    """An in-process consumer that receives every event unfiltered — audit.

    Declared in code, never derived from a request or a model's output, so no
    user can become one. That is the whole of its authority.
    """

    name: str


@dataclass(frozen=True)
class Subscription:
    """A handler, its owner, and the event types it wants.

    ``event_types`` of None means every event, which only a ``SystemOwner`` may
    ask for: a principal's entitlement can only be checked against named types.
    """

    name: str
    owner: Principal | SystemOwner
    handler: Subscriber
    event_types: frozenset[str] | None = None

    def wants(self, event: Event) -> bool:
        return self.event_types is None or event.key in self.event_types


class DeliveryGate:
    """The two checks, shared by every bus adapter."""

    def __init__(self, resolver: PermissionResolver | None = None) -> None:
        self._resolver = resolver

    # ── At subscribe time ───────────────────────────────────────────

    def check(self, subscription: Subscription) -> None:
        """Raise ``SubscriptionRefused`` unless the owner may subscribe."""
        owner = subscription.owner
        if isinstance(owner, SystemOwner):
            return
        name = subscription.name
        if not subscription.event_types:
            raise SubscriptionRefused(name, "a principal must name the event types it wants")
        if self._resolver is None:
            raise SubscriptionRefused(name, "no permission resolver — per-user mode only")
        unknown = sorted(t for t in subscription.event_types if capability_of_key(t) is None)
        if unknown:
            raise SubscriptionRefused(name, f"not event types: {', '.join(unknown)}")
        permissions = self._resolver(owner)
        denied = sorted(
            t for t in subscription.event_types
            if not hears(permissions, capability_of_key(t) or "", t.rsplit(".", 1)[-1])
        )
        if denied:
            raise SubscriptionRefused(
                name, f"{owner.id} may not hear: {', '.join(denied)} — that needs the "
                "capability behind it, or a read capability on its resource for successes"
            )

    # ── At every delivery ───────────────────────────────────────────

    def admit(self, subscription: Subscription, event: Event) -> Event | None:
        """This subscription's copy of ``event``, or None to skip it — for this
        subscription only.

        Raises when permissions cannot be resolved, so the bus retries rather
        than deciding anything on a database outage.
        """
        if not subscription.wants(event):
            return None
        owner = subscription.owner
        if isinstance(owner, SystemOwner):
            return event.with_body(copy.deepcopy(event.body))
        if self._resolver is None:
            return None
        if owner.tenant_id != event.header.tenant_id:
            return None  # never across tenants, whatever the grants say
        permissions = self._resolver(owner)
        if not hears(permissions, event.header.capability, event.header.outcome):
            return None
        resource = event.header.entity.type
        body = shape(event.body, permissions.filter_for(resource), permissions.denied_for(resource))
        return None if body is _SKIP else event.with_body(body)


def hears(permissions: Permissions, capability: str, outcome: str) -> bool:
    """Whether ``permissions`` may hear ``capability``'s ``outcome`` events.

    Holding the capability that emitted them, always. Otherwise, holding any
    ``read``-class capability on the same resource: hearing that something
    happened to a record is reading it (EVENT-DRIVEN-WORK.md §2, CRADLE-DECISIONS.md
    #32). That path hears successes only — a failed attempt is history about
    people, not data about the record. The read class is each capability's
    declared risk, which the build floors against its code.
    """
    if permissions.allows(capability):
        return True
    if outcome != "succeeded":
        return False
    from agent.authz.capabilities import declarations

    resource = capability.split(":", 1)[0]
    specs = declarations()
    return any(key.split(":", 1)[0] == resource and (spec := specs.get(key)) is not None
               and spec.risk == "read" for key in permissions.capabilities)


def shape(body: Any, row_filter: RowFilter | None, denied: frozenset[str]) -> Any:
    """Levels 3 and 4 applied to one subscriber's copy of a body.

    Returns ``_SKIP`` when the subscriber may not see the event at all. The rules,
    each failing closed:

    * A single row (a mapping) the filter excludes — skip.
    * A list — drop the rows the filter excludes; if rows existed and none
      survive, skip, because "someone listed records you cannot see" is itself
      the disclosure a restricted subscriber must not get.
    * Anything the filter cannot judge — no body (a failed call), a scalar, a
      non-row item in a list — skip or drop when a row filter applies at all.
    * Denied columns are removed from every row delivered, top-level keys only,
      exactly as ``permissions.project`` does for a query.
    """
    if isinstance(body, Mapping):
        if row_filter is not None and not row_filter.admits(body):
            return _SKIP
        return _strip(body, denied)
    if isinstance(body, list):
        return _shape_rows(body, row_filter, denied)
    if row_filter is not None:
        return _SKIP
    return copy.deepcopy(body)


def _shape_rows(rows: list[Any], row_filter: RowFilter | None, denied: frozenset[str]) -> Any:
    kept: list[Any] = []
    for row in rows:
        if isinstance(row, Mapping):
            if row_filter is None or row_filter.admits(row):
                kept.append(_strip(row, denied))
        elif row_filter is None:
            kept.append(copy.deepcopy(row))
    if rows and not kept and row_filter is not None:
        return _SKIP
    return kept


def _strip(row: Mapping[str, Any], denied: frozenset[str]) -> dict[str, Any]:
    return {k: copy.deepcopy(v) for k, v in row.items() if k not in denied}
