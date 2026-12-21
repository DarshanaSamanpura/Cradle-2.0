"""Setting an agent's limits — a condition on one of its delegations.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Limits: conditions on the
delegation, at the gate") and CRADLE-DECISIONS.md #21, #30.

A condition is a change of authority, so it is its own capability, audited like
any other, and set only by whoever manages the seat. It is validated before it
is stored (``agent/authz/conditions.py``) and must come with the sentence a
person approved it as — that sentence is what the seat page and every
"beyond limits" inbox item show. An LLM may draft both; it never sets them.

Changing or clearing a condition revokes the delegation row and adds a new one,
so the history of an agent's limits is the history of its delegations.

**Pre-approval under a rule** (CRADLE-DECISIONS.md #95): pre-authorizing an
external capability may carry a condition in the same language — "up to 100,000,
to a supplier bought from before" — and the agent acts without asking only while
it holds. A rule never lifts a limit, and nothing but ``external`` is ever
pre-authorized.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, declarations, requires
from agent.authz.conditions import InvalidCondition, validate
from agent.authz.facts import known_facts
from agent.authz.limits import known_metrics
from agent.services.agent_seats._manage import managed_agent_seat
from agent.services.authz_admin._shared import require_human
from agent.services.errors import Invalid, NotFound, Refused
from agent.transactions import connection, transactional


def _checked(capability: str, condition: str, description: str | None) -> tuple[str, str]:
    spec = declarations().get(capability)
    if spec is None:
        raise Refused(f"{capability} is not loaded here, so its limits cannot be checked")
    if not description or not description.strip():
        raise Invalid("a condition needs the plain-language sentence it was approved as")
    try:
        return (validate(condition, spec.params, known_metrics(), known_facts()),
                description.strip())
    except InvalidCondition as err:
        raise Invalid(f"the condition cannot be used: {err}") from None


@requires("org_agent:set_condition", risk="write", entity="seat_id",
          audit_fields=("capability", "condition", "description"))
@transactional
def set_delegation_condition(principal: Principal, seat_id: str, capability: str,
                             condition: str | None, description: str | None = None,
                             ) -> dict[str, Any]:
    """Set, change or — with no condition — clear the limit on a capability
    delegated to an agent seat you manage. Calls beyond it go to you instead."""
    require_human(principal)
    expression, sentence = (None, None) if condition is None else _checked(
        capability, condition, description)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "set this agent seat's limits")
        cur.execute(
            "UPDATE delegations d SET revoked_at = now(), revoked_by = %s "
            "FROM system_functions f WHERE f.id = d.function_id AND d.seat_id = %s "
            "AND f.key = %s AND d.revoked_at IS NULL RETURNING d.function_id, d.preauthorized, "
            "d.preauthorized_when, d.preauthorized_when_description, d.preauthorized_by",
            (uuid.UUID(principal.id), row["id"], capability),
        )
        current = cur.fetchone()
        if current is None:
            raise NotFound("delegation", capability)
        cur.execute(
            "INSERT INTO delegations (seat_id, function_id, granted_by, condition, "
            "condition_description, preauthorized, preauthorized_when, "
            "preauthorized_when_description, preauthorized_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (row["id"], current["function_id"], uuid.UUID(principal.id), expression, sentence,
             current["preauthorized"], current["preauthorized_when"],
             current["preauthorized_when_description"], current["preauthorized_by"]),
        )
    return {"seat_id": seat_id, "capability": capability, "condition": expression,
            "description": sentence}


@requires("org_agent:preauthorize", risk="write", entity="seat_id",
          audit_fields=("capability", "preauthorized", "when", "when_description"))
@transactional
def set_preauthorized(principal: Principal, seat_id: str, capability: str,
                      preauthorized: bool, when: str | None = None,
                      when_description: str | None = None) -> dict[str, Any]:
    """Let an agent seat you manage use an external capability without asking —
    always, or only ``when`` a rule holds, given with the sentence it is set as —
    still within its limits; or take that back. Only external capabilities:
    irreversible ones always go to a person (CRADLE-DECISIONS.md #22, #95)."""
    require_human(principal)
    spec = declarations().get(capability)
    if spec is None or spec.risk != "external":
        raise Refused(f"only an external capability can be pre-authorized, and {capability} "
                      "is not one")
    if preauthorized and not spec.preauthorizable:
        raise Refused(f"{capability} always asks a person — it is declared as never "
                      "pre-authorized")
    if when is not None and not preauthorized:
        raise Invalid("a rule says when to act without asking — it needs pre-authorization")
    rule, sentence = (None, None) if when is None else _checked(capability, when,
                                                                when_description)
    with connection().cursor() as cur:
        row = managed_agent_seat(cur, principal, seat_id, "pre-authorize for this agent seat")
        cur.execute(
            "UPDATE delegations d SET revoked_at = now(), revoked_by = %s "
            "FROM system_functions f WHERE f.id = d.function_id AND d.seat_id = %s "
            "AND f.key = %s AND d.revoked_at IS NULL "
            "RETURNING d.function_id, d.condition, d.condition_description",
            (uuid.UUID(principal.id), row["id"], capability),
        )
        current = cur.fetchone()
        if current is None:
            raise NotFound("delegation", capability)
        cur.execute(
            "INSERT INTO delegations (seat_id, function_id, granted_by, condition, "
            "condition_description, preauthorized, preauthorized_when, "
            "preauthorized_when_description, preauthorized_by) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (row["id"], current["function_id"], uuid.UUID(principal.id), current["condition"],
             current["condition_description"], preauthorized, rule, sentence,
             uuid.UUID(principal.id) if preauthorized else None),
        )
    return {"seat_id": seat_id, "capability": capability, "preauthorized": preauthorized,
            "when": rule, "when_description": sentence}
