"""The process map — how work is designed to flow, generated, never drawn.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §9 and VIRTUAL-EMPLOYEES.md §5a.

Nodes are seats, people's and agents'. Edges come only from what runs:

* **event** — from each seat holding a capability, through the event it emits,
  to each seat subscribed to that event, labelled with the subscription's
  approved filter sentence. A subscribed event nobody in view can cause comes
  from ``outside``.
* **escalation** — from an agent seat to the seat above, where its questions,
  stuck cases and budget alerts go.
* **limit** — a delegation with a condition: calls beyond it go to the seat above.
* **confirm** — a delegated capability a person must confirm (irreversible,
  unclassified, or external and not pre-authorized).

Because nothing is drawn by hand, the map cannot drift from what the system does
— the reasoning behind generating ``registry.json`` from the code.
"""

from __future__ import annotations

import uuid
from typing import Any

from agent.authz import Principal, declarations, requires
from agent.authz.decisions import resolve_subject
from agent.events.event import capability_of_key
from agent.services.process._scope import scope
from agent.transactions import connection, transactional

OUTSIDE = "outside"


def _nodes(cur: Any, seats: list[uuid.UUID]) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT p.id, p.title, p.seat_type, p.layer, p.reports_to, "
        "  p.implicit_for IS NOT NULL AS implicit, "
        "  (SELECT count(*) FROM position_holders h WHERE h.position_id = p.id "
        "   AND h.until IS NULL) AS holders "
        "FROM positions p WHERE p.id = ANY(%s) ORDER BY p.title", (seats,))
    return [{"id": str(r["id"]), "title": r["title"], "seat_type": r["seat_type"],
             "layer": r["layer"],
             "reports_to": None if r["reports_to"] is None else str(r["reports_to"]),
             "vacant": r["holders"] == 0 and not r["implicit"]} for r in cur.fetchall()]


def _event_edges(cur: Any, seats: list[uuid.UUID],
                 capabilities: dict[str, frozenset[str]]) -> list[dict[str, Any]]:
    cur.execute("SELECT seat_id, event_key, filter_description FROM seat_subscriptions "
                "WHERE retired_at IS NULL AND seat_id = ANY(%s) ORDER BY event_key", (seats,))
    edges = []
    for sub in cur.fetchall():
        to, capability = str(sub["seat_id"]), capability_of_key(sub["event_key"])
        producers = [s for s, held in capabilities.items() if capability in held and s != to]
        for source in producers or [OUTSIDE]:
            edges.append({"from": source, "to": to, "kind": "event", "event": sub["event_key"],
                          "label": sub["filter_description"]})
    return edges


def _agent_edges(cur: Any, seats: list[uuid.UUID]) -> list[dict[str, Any]]:
    cur.execute(
        "SELECT p.id, p.reports_to, f.key, f.risk_class, d.condition_description, "
        "  d.preauthorized, d.preauthorized_when_description FROM positions p "
        "LEFT JOIN delegations d ON d.seat_id = p.id AND d.revoked_at IS NULL "
        "LEFT JOIN system_functions f ON f.id = d.function_id AND f.retired_at IS NULL "
        "WHERE p.id = ANY(%s) AND p.seat_type = 'agent' ORDER BY p.id, f.key", (seats,))
    edges: list[dict[str, Any]] = []
    escalated: set[str] = set()
    specs = declarations()
    for r in cur.fetchall():
        seat, up = str(r["id"]), str(r["reports_to"])
        if seat not in escalated:
            escalated.add(seat)
            edges.append({"from": seat, "to": up, "kind": "escalation", "label": "asks up"})
        if r["key"] is None:
            continue
        if r["condition_description"]:
            edges.append({"from": seat, "to": up, "kind": "limit", "capability": r["key"],
                          "label": r["condition_description"]})
        risk = r["risk_class"]
        spec = specs.get(r["key"])
        preauthorized = r["preauthorized"] and (spec is None or spec.preauthorizable)
        if risk in (None, "irreversible") or (risk == "external" and not preauthorized):
            edges.append({"from": seat, "to": up, "kind": "confirm", "capability": r["key"],
                          "label": f"{r['key']} — {risk or 'unclassified'}, a person confirms"})
        elif risk == "external" and r["preauthorized_when_description"]:
            edges.append({"from": seat, "to": up, "kind": "confirm", "capability": r["key"],
                          "label": f"{r['key']} — external, a person confirms unless: "
                                   f"{r['preauthorized_when_description']}"})
    return edges


@requires("org_process:read_map", risk="read")
@transactional
def get_process_map(principal: Principal) -> dict[str, Any]:
    """How work flows through your part of the chart: seats, the events that pass
    work between them, and where agents' work goes up to a person."""
    with connection().cursor() as cur:
        seats = scope(cur, principal)
        nodes = _nodes(cur, seats)
        capabilities = {n["id"]: resolve_subject(connection(), n["id"]).capabilities
                        for n in nodes}
        edges = _event_edges(cur, seats, capabilities) + _agent_edges(cur, seats)
    return {"nodes": nodes, "edges": edges}
