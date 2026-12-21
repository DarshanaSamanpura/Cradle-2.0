"""The authorization principal — who is asking.

DERIVED FROM docs/reference/AUTHORIZATION.md §2 (Principals) and
docs/reference/VIRTUAL-EMPLOYEES.md §2 (Positions and holders).

Humans and agents are the same kind of thing: an identity that holds
entitlements. Keeping them one type is what lets every decision, every group
binding and every audit record treat them identically, instead of growing a
parallel mechanism for agents.

``owner_id`` is the whole reason a Buddy is expressible. A Buddy is an agent
whose owner is a human, and its entitlements resolve to its owner's — so nothing
else in the framework needs to know that Buddies exist.

Constructed **only** at an adapter boundary: an HTTP route reads it from the
verified JWT, and a tool adapter builds it from the agent's own identity plus its
owner. Never from anything a model emitted — that is the one place untrusted text
sits near identity, and it is the boundary worth guarding hardest.

**Seats.** A caller may act in a *seat* — a position on the organization chart
it holds. It then carries two identities: ``id`` says who did it, ``seat_id`` on
whose authority, and every decision reads the seat's permissions. Positions are
principals in the database (``kind = 'position'``) so groups can bind to them,
but a position never calls anything, so no ``Principal`` object is ever a
position: that kind is deliberately absent from ``PrincipalKind``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from agent.authz.permissions import Permissions, intersect

PrincipalKind = Literal["human", "agent"]


@dataclass(frozen=True)
class Principal:
    """Who is making a call, for authorization purposes.

    Frozen because a principal is decided once at the adapter boundary and must
    not be edited on the way down — a service function that could rewrite its
    own caller is not an enforcement point.

    ``tenant_id`` is nullable so single-tenant projects ignore it, but it is
    present from the first commit rather than retrofitted: adding a tenancy
    dimension to an authorization model already in production means revisiting
    every decision that was written without one.
    """

    id: str
    kind: PrincipalKind
    owner_id: str | None = None
    tenant_id: str | None = None
    #: The position this caller acts in, if any — checked against current
    #: holdership by the adapter that built the principal, every request.
    seat_id: str | None = None
    #: Resolved once per request by the adapter that built this principal.
    #: ``None`` means nobody resolved them, which every decision treats as deny
    #: — the framework never resolves lazily, because a capability is called
    #: from a request that already holds a connection and quietly opening
    #: another would hide both the cost and the omission.
    permissions: Permissions | None = None
    #: The person an agent is acting for right now — the Screen Assistant answering
    #: someone in the Assistant panel (CRADLE-DECISIONS.md #104). Its permissions are
    #: then the intersection of both, and the audit names that person.
    on_behalf_of: str | None = None

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("Principal.id is required")
        if self.kind not in ("human", "agent"):
            raise ValueError(f"Principal.kind must be 'human' or 'agent', got {self.kind!r}")
        if self.kind == "human" and self.owner_id is not None:
            # A human owning another principal is the Buddy relationship pointing
            # the wrong way. Caught here because the alternative is an entitlement
            # resolution that silently walks to somebody else's permissions.
            raise ValueError("a human principal cannot have an owner_id")
        if self.owner_id == self.id:
            raise ValueError("a principal cannot own itself")
        if self.seat_id is not None and self.seat_id == self.id:
            raise ValueError("a principal cannot be its own seat")
        if self.on_behalf_of is not None and self.kind != "agent":
            raise ValueError("only an agent acts on behalf of someone")

    def with_permissions(self, permissions: Permissions) -> Principal:
        """This principal, carrying resolved permissions. The type stays frozen."""
        return replace(self, permissions=permissions)

    def for_person(self, person: Principal) -> Principal:
        """This agent, acting for ``person``: it may do only what both may, and
        the audit names the person. Deny-all when either was never resolved."""
        mine, theirs = self.permissions, person.permissions
        both = (Permissions(on_behalf_only=True) if mine is None or theirs is None
                else intersect(mine, theirs))
        return replace(self, permissions=both, on_behalf_of=person.id)

    def in_seat(self, seat_id: str | None) -> Principal:
        """This principal acting in ``seat_id`` (or in none). Permissions are
        dropped, because they belonged to whatever it was acting in before."""
        return replace(self, seat_id=seat_id, permissions=None)

    @property
    def is_agent(self) -> bool:
        return self.kind == "agent"

    @property
    def acts_for(self) -> str:
        """The principal whose entitlements apply — its seat, its owner, or itself.

        A caller in a seat acts on the seat's authority alone; its own groups do
        not apply while it acts there. That is what keeps separation of duties:
        a person holding a preparer and an approver seat is only ever one of them
        at a time, never the union.

        A Buddy's entitlements are exactly its owner's, resolved per call rather
        than snapshotted, so revoking a group from the human takes effect on the
        agent's next request with nothing to invalidate.

        An agent with no owner (a future background or system agent) acts for
        itself; those are out of scope for this phase and are gated at the agent
        rather than inside it.
        """
        return self.seat_id or self.owner_id or self.id
