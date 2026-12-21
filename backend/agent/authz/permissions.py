"""A principal's resolved permissions, and the pure machinery over them.

DERIVED FROM docs/reference/AUTHORIZATION.md §3 (Data model) and the four
authorization levels.

Everything here is pure: composition, column projection and predicate
compilation take values in and return values out. Resolution against the
database lives in ``decisions.py``, so the parts most likely to be subtly wrong
are testable without a container.

The four levels resolve to three things on a ``Permissions`` value:

* levels 1 and 2 — ``capabilities``, the keys this principal may invoke;
* level 3 — ``denied_columns``, per resource;
* level 4 — ``row_filters``, per resource (see ``RowFilter``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from agent.authz import row_match

# Operators a row predicate may use. Enumerated rather than open, because the
# alternative is accepting a SQL fragment from a database column — which is how
# a restriction mechanism becomes an injection vector.
_OPERATORS: dict[str, str] = {
    "eq": "=",
    "ne": "<>",
    "lt": "<",
    "lte": "<=",
    "gt": ">",
    "gte": ">=",
}
_LIST_OPERATORS = {"in": "= ANY(%s)", "not_in": "<> ALL(%s)"}
_NULL_OPERATORS = {"is_null": "IS NULL", "is_not_null": "IS NOT NULL"}

# A column name, not an expression. Validated because it is interpolated into
# SQL — a parameter placeholder cannot stand in for an identifier.
_IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


class RestrictionError(Exception):
    """A restriction that cannot be understood.

    Raised rather than ignored. A malformed restriction that is skipped grants
    access the author meant to withhold, so the only safe reading of "I do not
    understand this" is "deny".
    """


@dataclass(frozen=True)
class Predicate:
    """One row-level condition: ``{"field": ..., "op": ..., "value": ...}``."""

    field: str
    op: str
    value: Any = None

    def __post_init__(self) -> None:
        if not _IDENTIFIER_RE.match(self.field):
            raise RestrictionError(
                f"predicate field {self.field!r} is not a plain column name. It is "
                "interpolated into SQL, because a placeholder cannot stand in for "
                "an identifier, so it may not be an expression"
            )
        if self.op not in _OPERATORS and self.op not in _LIST_OPERATORS and self.op not in _NULL_OPERATORS:
            raise RestrictionError(
                f"unknown predicate operator {self.op!r}. Allowed: "
                f"{', '.join(sorted({*_OPERATORS, *_LIST_OPERATORS, *_NULL_OPERATORS}))}"
            )
        if self.op in _LIST_OPERATORS and not isinstance(self.value, (list, tuple)):
            raise RestrictionError(f"operator {self.op!r} needs a list value")
        if self.op in _LIST_OPERATORS and len({type(v) for v in self.value if v is not None}) > 1:
            # The driver cannot bind a mixed-type array, so the SQL would never run;
            # refusing here makes Python and SQL fail closed identically.
            raise RestrictionError(f"operator {self.op!r} needs list values of one type")

    @classmethod
    def from_json(cls, raw: Any) -> Predicate:
        """Build from a stored ``jsonb`` value, raising on anything unexpected."""
        if not isinstance(raw, Mapping):
            raise RestrictionError(f"a row predicate must be an object, got {type(raw).__name__}")
        missing = {"field", "op"} - set(raw)
        if missing:
            raise RestrictionError(f"row predicate is missing {', '.join(sorted(missing))}")
        return cls(field=str(raw["field"]), op=str(raw["op"]), value=raw.get("value"))

    def to_sql(self) -> tuple[str, list[Any]]:
        """This predicate as a SQL fragment plus its parameters."""
        column = f'"{self.field}"'
        if self.op in _NULL_OPERATORS:
            return f"{column} {_NULL_OPERATORS[self.op]}", []
        if self.op in _LIST_OPERATORS:
            return f"{column} {_LIST_OPERATORS[self.op]}", [list(self.value)]
        return f"{column} {_OPERATORS[self.op]} %s", [self.value]

    def matches(self, row: Mapping[str, Any]) -> bool:
        """Whether ``row`` satisfies this predicate — the SQL semantics, in Python.

        Used where the row being judged is in an event body rather than a table.
        It must never admit a row the SQL would exclude; ``row_match`` explains
        how it copes with a body that has lost its column types. A field the row
        does not have matches nothing, where SQL would error.
        """
        if self.field not in row:
            return False
        actual = row[self.field]
        if self.op in _NULL_OPERATORS:
            return (actual is None) == (self.op == "is_null")
        if self.op in _LIST_OPERATORS:
            return row_match.in_list(self.op, actual, list(self.value))
        return row_match.holds(self.op, actual, self.value)


#: A predicate that matches nothing. What an unreadable restriction becomes, so
#: that failing to understand a rule shows the principal no rows rather than all
#: of them.
DENY_ALL = Predicate(field="deny_all_sentinel", op="is_null")


@dataclass(frozen=True)
class RowFilter:
    """Which rows a principal may see, for one resource.

    Shaped as a disjunction of conjunctions plus a conjunction, because that is
    what the composition rules actually produce and collapsing it earlier would
    lose meaning:

        (group A's predicates AND-ed)  OR  (group B's ...)   AND   principal's

    ``alternatives`` is the OR — least restrictive across the groups that grant
    the capability. ``required`` is the AND — principal scope, which may only
    tighten. An unrestricted resource has no ``RowFilter`` at all rather than an
    empty one, so "no filter" and "a filter that matches everything" cannot be
    confused.
    """

    alternatives: tuple[tuple[Predicate, ...], ...] = ()
    required: tuple[Predicate, ...] = ()

    def admits(self, row: Mapping[str, Any]) -> bool:
        """Whether ``row`` passes this filter — ``compile_filter``'s logic, in Python."""
        if self.alternatives and not any(
            all(p.matches(row) for p in conjunction) for conjunction in self.alternatives
        ):
            return False
        return all(p.matches(row) for p in self.required)


@dataclass(frozen=True)
class Condition:
    """A limit on one delegated capability: a CEL expression the call must
    satisfy for the agent to act alone, and the sentence a person approved it as.
    See ``conditions.py``."""

    expression: str
    description: str


@dataclass(frozen=True)
class Rule:
    """When an agent seat may make an external call without asking
    (CRADLE-DECISIONS.md #95): a condition in the limits' language and the sentence
    it was set as, the delegation row carrying it — the rule's version — and who
    set it."""

    id: str
    condition: Condition
    set_by: str | None = None


@dataclass(frozen=True)
class Budget:
    """A cap on one ledger metric for one period, for an agent seat."""

    metric: str
    period: str
    cap: float
    warn_at: float = 0.8


@dataclass(frozen=True)
class Permissions:
    """What one principal may do, resolved for one request.

    ``conditions`` are an agent's limits, per capability (VIRTUAL-EMPLOYEES.md
    §4). Holding a capability with conditions means "may, within these" — every
    one must hold, inherited ones from further up the chain included.
    """

    capabilities: frozenset[str] = frozenset()
    denied_columns: Mapping[str, frozenset[str]] = field(default_factory=dict)
    row_filters: Mapping[str, RowFilter] = field(default_factory=dict)
    conditions: Mapping[str, tuple[Condition, ...]] = field(default_factory=dict)
    #: External capabilities an agent may use without asking each time
    #: (``INBOX.md`` §3). Meaningless for people, whom the risk gate never stops.
    preauthorized: frozenset[str] = frozenset()
    #: For a pre-authorized capability with a rule, the rule: without asking only
    #: while it holds (CRADLE-DECISIONS.md #95). Absent means always.
    rules: Mapping[str, Rule] = field(default_factory=dict)
    #: An agent seat's budgets (``INBOX.md`` §8): at a cap it starts no new work.
    budgets: tuple[Budget, ...] = ()
    #: What the seat does at its ``tokens`` cap — ``stop`` or ``measure`` — when it
    #: overrides the application's ``COMPUTE_AT_CAP`` (CRADLE-DECISIONS.md #90).
    compute_at_cap: str | None = None
    #: Usable only for a person, intersected with theirs (``intersect``): the
    #: Screen Assistant's (CRADLE-DECISIONS.md #104). The gate refuses every call
    #: by a principal holding these with no ``on_behalf_of``.
    on_behalf_only: bool = False

    def allows(self, capability: str) -> bool:
        return capability in self.capabilities

    def conditions_for(self, capability: str) -> tuple[Condition, ...]:
        return self.conditions.get(capability, ())

    def denied_for(self, resource: str) -> frozenset[str]:
        return self.denied_columns.get(resource, frozenset())

    def filter_for(self, resource: str) -> RowFilter | None:
        return self.row_filters.get(resource)


# ── Composition ─────────────────────────────────────────────────────


def compose_denied_columns(per_group: Sequence[frozenset[str]]) -> frozenset[str]:
    """Combine one resource's column restrictions across the groups granting it.

    **Least restrictive wins**: a column is denied only where *every* contributing
    group denies it, so adding a group never takes access away — the behaviour an
    administrator expects when they add one. A group with no restriction for the
    resource contributes the empty set, which empties the intersection, which is
    exactly that rule.

    Only groups that actually grant the resource are passed in. Were every group
    a principal belongs to allowed to vote, joining any unrelated unrestricted
    group would quietly loosen restrictions elsewhere, and a restricted-viewer
    group would stop restricting the moment its members belonged to anything
    else. A restriction travels with the grant it qualifies.
    """
    if not per_group:
        return frozenset()
    denied = per_group[0]
    for other in per_group[1:]:
        denied &= other
    return denied


def tighten(base: frozenset[str], extra: frozenset[str]) -> frozenset[str]:
    """Apply principal-scope column restrictions on top of group ones.

    Union, never difference: principal scope may only *tighten*. A genuine
    exception is handled with a group, so access widens in exactly one place and
    narrows in exactly one other.
    """
    return base | extra


def combine_row_filters(
    per_group: Sequence[tuple[Predicate, ...]],
    principal_predicates: tuple[Predicate, ...],
) -> RowFilter | None:
    """Compose one resource's row restrictions.

    A row is visible if *any* granting group would show it, so groups compose
    with OR, each contributing the conjunction of its own predicates. A group
    with no predicate is unrestricted, and OR-ing with "everything" leaves
    everything — so one such group removes the group-level filter entirely,
    matching how columns behave and for the same reason.

    Principal-scope predicates are required on top, because principal scope may
    only narrow. They apply even where the groups impose no filter, which is what
    makes "this principal sees only their own records" expressible.

    Returns ``None`` when nothing is restricted, so "no filter" and "a filter
    matching everything" cannot be confused.
    """
    unrestricted = any(preds == () for preds in per_group) if per_group else True
    alternatives = () if unrestricted else tuple(p for p in per_group if p)
    if not alternatives and not principal_predicates:
        return None
    return RowFilter(alternatives=alternatives, required=principal_predicates)


def _both(a: RowFilter | None, b: RowFilter | None) -> RowFilter | None:
    """A row both filters admit: their ORs distributed into one, their ANDs joined."""
    if a is None or b is None:
        return b if a is None else a
    if not a.alternatives or not b.alternatives:
        alternatives = a.alternatives or b.alternatives
    else:
        alternatives = tuple((*x, *y) for x in a.alternatives for y in b.alternatives)
    return RowFilter(alternatives=alternatives, required=(*a.required, *b.required))


def intersect(agent: Permissions, person: Permissions) -> Permissions:
    """What an agent may do for a person: only what both may — the capabilities
    both hold, every column either may not see hidden, only rows both may see, and
    both sides' conditions. The agent's budgets, pre-authorizations and the rest are
    its own (CRADLE-DECISIONS.md #104)."""
    capabilities = agent.capabilities & person.capabilities
    resources = {key.split(":", 1)[0] for key in capabilities}
    denied = {r: cols for r in resources
              if (cols := tighten(agent.denied_for(r), person.denied_for(r)))}
    filters = {r: f for r in resources
               if (f := _both(agent.filter_for(r), person.filter_for(r))) is not None}
    conditions = {k: (*agent.conditions_for(k), *person.conditions_for(k))
                  for k in capabilities if agent.conditions_for(k) or person.conditions_for(k)}
    preauthorized = agent.preauthorized & capabilities
    return replace(agent, capabilities=capabilities, denied_columns=denied,
                   row_filters=filters, conditions=conditions, preauthorized=preauthorized,
                   rules={k: r for k, r in agent.rules.items() if k in preauthorized})


# ── Level 3: projection ─────────────────────────────────────────────


def project(
    rows: Iterable[Mapping[str, Any]], resource: str, permissions: Permissions
) -> list[dict[str, Any]]:
    """Strip the columns this principal may not see.

    Central rather than per service, so a new read cannot forget it. Copies
    rather than mutating, because the caller may be holding rows from a cache.
    """
    denied = permissions.denied_for(resource)
    if not denied:
        return [dict(row) for row in rows]
    return [{k: v for k, v in row.items() if k not in denied} for row in rows]


# ── Level 4: predicate compilation ──────────────────────────────────


def compile_filter(row_filter: RowFilter | None) -> tuple[str, list[Any]]:
    """Compile a row filter into a parameterised WHERE fragment.

    Returns ``("", [])`` when nothing is restricted, so a caller can append it
    unconditionally. Only column names are interpolated, and ``Predicate``
    validates that each is a plain identifier; every value is a parameter.
    """
    if row_filter is None:
        return "", []

    parts: list[str] = []
    params: list[Any] = []

    if row_filter.alternatives:
        branches: list[str] = []
        for conjunction in row_filter.alternatives:
            sql, values = _conjoin(conjunction)
            if sql:
                branches.append(f"({sql})")
                params.extend(values)
        if branches:
            parts.append(f"({' OR '.join(branches)})")

    if row_filter.required:
        sql, values = _conjoin(row_filter.required)
        if sql:
            parts.append(f"({sql})")
            params.extend(values)

    return " AND ".join(parts), params


def _conjoin(predicates: Sequence[Predicate]) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    for predicate in predicates:
        sql, values = predicate.to_sql()
        clauses.append(sql)
        params.extend(values)
    return " AND ".join(clauses), params
