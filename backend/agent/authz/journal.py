"""The case journal — what happened to each case, written with the action.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §4 and CRADLE-DECISIONS.md #24, #32.

``@requires`` writes one entry for every **successful, non-read** call of a
capability that declares the record it acts on (``entity=`` or
``entity_from_result=``), **inside the action's transaction**: if the action
committed, its entry exists; if it rolled back, neither does. That is what
makes the journal, not the event stream, the source of truth for a case's
history — events are wake-up calls and may be lost.

A capability may also declare the other cases an action touches —
``related={"invoice": "invoice_ids"}`` — and the entry is then found in each of
their histories too.

Approvals from the inbox carry the item and the person's approving message,
set around the execution by ``approval``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent.authz.capabilities import CapabilitySpec


@dataclass(frozen=True)
class _Approval:
    item_id: str
    message: int | None


_approval: ContextVar[_Approval | None] = ContextVar("cradle_journal_approval", default=None)


@contextmanager
def approval(item_id: str, message: int | None) -> Iterator[None]:
    """Mark the calls inside as carrying out an inbox approval."""
    token = _approval.set(_Approval(item_id, message))
    try:
        yield
    finally:
        _approval.reset(token)


def journalled(spec: CapabilitySpec, declares_entity: bool) -> bool:
    """Whether calls of this capability are journalled — and so need a unit of
    work around them, which only exists where there is a database."""
    from agent.transactions import available

    return declares_entity and spec.risk != "read" and available()


def _ids(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list | tuple | set | frozenset):
        return [str(v) for v in value if v is not None]
    return [str(value)]


def related_refs(spec: CapabilitySpec, arguments: Mapping[str, Any]) -> list[str]:
    return sorted({f"{resource}:{i}" for resource, param in spec.related.items()
                   for i in _ids(arguments.get(param))})


def write(spec: CapabilitySpec, principal: Any, entity_id: str | None,
          arguments: Mapping[str, Any]) -> None:
    """One journal entry for a successful call, in the current transaction."""
    if entity_id is None:
        return
    from agent.events.correlation import current
    from agent.transactions import connection

    approval_ = _approval.get()
    tenant = getattr(principal, "tenant_id", None)
    seat = getattr(principal, "seat_id", None)
    with connection().cursor() as cur:
        cur.execute(
            "INSERT INTO case_journal (tenant_id, case_ref, related, capability, seat_id, "
            "actor_id, actor_kind, item_id, approval_message, correlation_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (tenant, f"{spec.key.split(':', 1)[0]}:{entity_id}", related_refs(spec, arguments),
             spec.key, seat, str(principal.id), principal.kind,
             None if approval_ is None else approval_.item_id,
             None if approval_ is None else approval_.message, current()),
        )
