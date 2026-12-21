"""Checking a setup assistant's proposal before anyone sees it.

DERIVED FROM docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Setting up by conversation").

A proposal is only ever shown, never applied here; the person applies it through
the ordinary endpoints, which check everything again. This check exists so a
card never offers what those endpoints would refuse, or what the seat could
never be given: capabilities only from what the seat above holds, events only
ones the seat could hear, limits and filters only through the same validators the
endpoints use, with the sentence a person will approve. Private to this package.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from agent.authz import declarations
from agent.authz.conditions import PERIODS, InvalidCondition, validate, validate_filter
from agent.authz.facts import known_facts
from agent.authz.limits import known_metrics
from agent.seats.piles import known_piles
from agent.setup_assistant import SetupContext

_METRIC = re.compile(r"^[a-z][a-z0-9_]*$")


class InvalidProposal(ValueError):
    """A proposal that cannot be offered, with the reason in plain words."""


def checked(proposal: Mapping[str, Any], ctx: SetupContext,
            events: frozenset[str] = frozenset()) -> dict[str, Any]:
    """The proposal, normalized, if it can be offered for this seat. ``events`` is
    the live event catalogue a subscription must come from."""
    kind = proposal.get("kind")
    check = _CHECKS.get(kind) if isinstance(kind, str) else None
    if check is None:
        raise InvalidProposal(f"there is no such kind of change as {kind!r}")
    if kind == "subscribe" and proposal.get("event_key") not in events:
        raise InvalidProposal(f"there is no event {proposal.get('event_key')!r}")
    return {"kind": kind, **check(proposal, ctx)}


def _keys(proposal: Mapping[str, Any]) -> list[str]:
    keys = proposal.get("capabilities")
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
        raise InvalidProposal("it names no capabilities")
    return list(dict.fromkeys(keys))


def _givable(ctx: SetupContext) -> set[str]:
    return set(ctx.delegable) | set(ctx.delegated)


def _delegate(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    keys = _keys(p)
    beyond = [k for k in keys if k not in _givable(ctx)]
    if beyond:
        raise InvalidProposal(f"{ctx.reports_to} does not hold {', '.join(beyond)}, so this "
                              "seat cannot be given it")
    new = [k for k in keys if k not in ctx.delegated]
    if not new:
        raise InvalidProposal("it can already do all of that")
    return {"capabilities": new}


def _revoke(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    keys = _keys(p)
    absent = [k for k in keys if k not in ctx.delegated]
    if absent:
        raise InvalidProposal(f"it does not have {', '.join(absent)} to take away")
    return {"capabilities": keys}


def _capability(p: Mapping[str, Any], ctx: SetupContext) -> str:
    key = p.get("capability")
    if not isinstance(key, str) or key not in _givable(ctx):
        raise InvalidProposal(f"{key!r} is not something this seat has or could be given")
    return key


def _limit(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    key, condition = _capability(p, ctx), p.get("condition")
    if condition is None:
        return {"capability": key, "condition": None, "description": None}
    sentence = p.get("description")
    if not isinstance(condition, str) or not isinstance(sentence, str) or not sentence.strip():
        raise InvalidProposal("a limit needs both the rule and the sentence a person approves")
    spec = declarations().get(key)
    if spec is None:
        raise InvalidProposal(f"{key} is not loaded here, so its limits cannot be checked")
    try:
        rule = validate(condition, spec.params, known_metrics(), known_facts())
    except InvalidCondition as err:
        raise InvalidProposal(f"the limit cannot be used: {err}") from None
    return {"capability": key, "condition": rule, "description": sentence.strip()}


def _ask_first(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    key, ask = _capability(p, ctx), p.get("ask")
    spec = declarations().get(key)
    if spec is None or spec.risk != "external":
        raise InvalidProposal(f"only an outside action can skip asking first, and {key} is not one")
    if not isinstance(ask, bool):
        raise InvalidProposal("it does not say whether to ask first")
    if not ask and not spec.preauthorizable:
        raise InvalidProposal(f"{key} always asks a person first")
    return {"capability": key, "ask": ask}


def _could_hear(keys: Iterable[str], event_key: str) -> bool:
    """``hears`` over a set of keys rather than resolved permissions: the seat may
    be given a read capability in the same conversation."""
    parts = event_key.split(".")
    if len(parts) != 3:
        return False
    resource, action, outcome = parts
    held, specs = set(keys), declarations()
    if f"{resource}:{action}" in held:
        return True
    return outcome == "succeeded" and any(
        k.split(":", 1)[0] == resource and (s := specs.get(k)) is not None and s.risk == "read"
        for k in held)


def _subscribe(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    event = p.get("event_key")
    if not isinstance(event, str) or not (event in ctx.subscribable or _could_hear(_givable(ctx), event)):
        raise InvalidProposal(f"this seat could never hear {event!r}")
    out: dict[str, Any] = {"event_key": event, "filter": None, "filter_description": None,
                           "pile": None, "stuck_after_hours": None}
    if p.get("filter") is not None:
        sentence = p.get("filter_description")
        if not isinstance(sentence, str) or not sentence.strip():
            raise InvalidProposal("a filter needs the sentence a person approves")
        try:
            out["filter"] = validate_filter(str(p["filter"]))
        except InvalidCondition as err:
            raise InvalidProposal(f"the filter cannot be used: {err}") from None
        out["filter_description"] = sentence.strip()
    pile, hours = p.get("pile"), p.get("stuck_after_hours")
    if pile is not None and pile not in known_piles():
        raise InvalidProposal(f"there is no pile called {pile!r}")
    if hours is not None and (pile is None or not isinstance(hours, int) or hours < 1):
        raise InvalidProposal("a stuck deadline needs a pile, and at least one hour")
    out.update(pile=pile, stuck_after_hours=hours)
    return out


def _unsubscribe(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    event = p.get("event_key")
    if not any(s.get("event_key") == event for s in ctx.subscriptions):
        raise InvalidProposal(f"it does not work on {event!r} now")
    return {"event_key": event}


def _budget(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    metric, period, cap, warn = p.get("metric"), p.get("period"), p.get("cap"), p.get("warn_at", 0.8)
    if not isinstance(metric, str) or not _METRIC.match(metric):
        raise InvalidProposal("a budget's metric must be a lowercase name such as messages_sent")
    if period not in PERIODS:
        raise InvalidProposal(f"a budget's period is one of {', '.join(PERIODS)}")
    if cap is not None and (not isinstance(cap, (int, float)) or isinstance(cap, bool) or cap <= 0):
        raise InvalidProposal("a budget's cap must be more than zero — or none, to remove it")
    if not isinstance(warn, (int, float)) or isinstance(warn, bool) or not 0 < warn <= 1:
        raise InvalidProposal("the warning point is a share of the cap, above 0 and at most 1")
    return {"metric": metric, "period": period, "cap": cap, "warn_at": float(warn)}


def _describe(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    from agent.services.agent_seats.seats import DESCRIPTION_MAX

    text = p.get("description")
    if not isinstance(text, str) or not text.strip():
        raise InvalidProposal("a job description needs the text the agent will work from")
    if len(text.strip()) > DESCRIPTION_MAX:
        raise InvalidProposal(f"a job description is at most {DESCRIPTION_MAX} characters")
    if text.strip() == ctx.description.strip():
        raise InvalidProposal("that is its job description already")
    return {"description": text.strip()}


def _memory(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    """Memory instructions (CRADLE-DECISIONS.md #106): the four parts, checked as the
    field is; ``links`` the anchor kinds they link to — declared ones only — and
    ``missing`` the kinds they would need that the project has not declared."""
    from agent.seats.memory import PARTS, cleaned

    try:
        parts = cleaned({key: p.get(key) for key, _ in PARTS})
    except ValueError as err:
        raise InvalidProposal(str(err)) from err
    if parts is None:
        raise InvalidProposal("memory instructions need at least one of their four parts")
    if parts == cleaned(ctx.memory):
        raise InvalidProposal("those are its memory instructions already")
    declared = {a["kind"] for a in ctx.anchors}
    links, missing = _names(p, "links"), _names(p, "missing")
    invented = [k for k in links if k not in declared]
    if invented:
        raise InvalidProposal(f"{', '.join(invented)} is not a kind of thing this system "
                              "links memories to — name it as missing instead")
    return {**parts, "links": links, "missing": [k for k in missing if k not in declared]}


def _names(p: Mapping[str, Any], field: str) -> list[str]:
    names = p.get(field) or []
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise InvalidProposal(f"{field} is a list of names")
    return list(dict.fromkeys(n.strip() for n in names if n.strip()))


def _deadline(p: Mapping[str, Any], ctx: SetupContext) -> dict[str, Any]:
    hours = p.get("hours")
    if not isinstance(hours, int) or isinstance(hours, bool) or not 1 <= hours <= 24 * 90:
        raise InvalidProposal("an item deadline is between 1 hour and 90 days")
    return {"hours": hours}


_CHECKS: dict[str, Callable[[Mapping[str, Any], SetupContext], dict[str, Any]]] = {
    "delegate": _delegate, "revoke": _revoke, "limit": _limit, "ask_first": _ask_first,
    "subscribe": _subscribe, "unsubscribe": _unsubscribe, "budget": _budget, "deadline": _deadline,
    "describe": _describe, "memory": _memory,
}
