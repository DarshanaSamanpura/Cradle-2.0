"""Whether a group is within an administrator's reach — the escalation rule.

DERIVED FROM docs/reference/AUTHORIZATION.md §6a ("Administration without
escalation").

Every write an administrator makes to a group has one question behind it: after
this change, could the group give *anyone* — the administrator included — more
than the administrator already has? If so, the write is refused.

**A group is within reach** when, for the administrator:

1. every capability the group grants is one they hold; and
2. for every resource the group grants, the group hides at least the columns
   hidden from them, and filters rows at least as strictly as they are filtered.

The second half is not optional. Grants compose least-restrictively across
groups — if any granting group shows ``salary``, the member sees it — so an
administrator with ``salary`` hidden who joins, or grants into, an unrestricted
group would lift their own restriction without gaining a single capability.

**Row strictness is judged syntactically, and conservatively.** Deciding whether
one predicate implies another in general is a theorem-proving problem; this
asks only whether the group's predicates *contain* the administrator's: every
predicate they are required to satisfy, and all of at least one of their
alternatives. A group that is in fact as strict but written differently is
refused. That costs an administrator a rephrasing, never an escalation.

Pure: no database, so every case is testable directly.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from agent.authz.permissions import Permissions, Predicate, RowFilter


@dataclass(frozen=True)
class GroupGrant:
    """What one group gives its members, as ``resolve`` would read it."""

    capabilities: frozenset[str]
    denied: Mapping[str, frozenset[str]] = field(default_factory=dict)
    predicates: Mapping[str, tuple[Predicate, ...]] = field(default_factory=dict)

    def with_capability(self, key: str) -> GroupGrant:
        return GroupGrant(self.capabilities | {key}, self.denied, self.predicates)


def _resource(key: str) -> str:
    return key.split(":", 1)[0]


def _contains(group: Sequence[Predicate], row_filter: RowFilter) -> bool:
    """The group's conjunction includes everything ``row_filter`` demands."""
    if not all(p in group for p in row_filter.required):
        return False
    return not row_filter.alternatives or any(
        all(p in group for p in alternative) for alternative in row_filter.alternatives
    )


def shortfall(holder: Permissions, group: GroupGrant) -> list[str]:
    """Why ``group`` is beyond ``holder``'s reach — empty when it is within it."""
    reasons: list[str] = []
    missing = sorted(group.capabilities - holder.capabilities)
    if missing:
        reasons.append(f"it grants capabilities you do not hold: {', '.join(missing)}")
    for resource in sorted({_resource(k) for k in group.capabilities}):
        shown = sorted(holder.denied_for(resource) - group.denied.get(resource, frozenset()))
        if shown:
            reasons.append(
                f"it shows {resource} columns hidden from you: {', '.join(shown)}"
            )
        row_filter = holder.filter_for(resource)
        if row_filter is not None and not _contains(group.predicates.get(resource, ()), row_filter):
            reasons.append(f"it filters {resource} rows less strictly than you are filtered")
    return reasons


def unrestricted_on(holder: Permissions, resource: str) -> bool:
    """No column or row restriction on ``resource`` — the condition for lifting
    someone else's restriction there, since nobody may lift one they are under."""
    return not holder.denied_for(resource) and holder.filter_for(resource) is None
