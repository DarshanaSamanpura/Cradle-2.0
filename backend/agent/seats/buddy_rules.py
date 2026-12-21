"""Who has a buddy, whether it is paused, and its calls a day — the rules alone.

DERIVED FROM CRADLE-DECISIONS.md #114 (B1, B2, Q3, Q4 — decided with the developer
on 2026-11-04). Pure functions over what ``buddies.reconcile`` reads, so the rules
are testable without a database.

* **Switches.** A person's own switch beats their groups'; among their groups
  (their own and those of the seats they hold), off wins — an administrator who
  switched a group off is never overridden by another group being on.
* **Who has one.** A person on the chart has a buddy, paused while switched off.
  A person off the chart has one only while switched on; switched off after
  having one, it is paused, not removed — memory kept. Leaving the chart with no
  switch on retires it, its records kept, and coming back reopens the same one.
* **Calls a day.** The person's own figure, else the lowest of their groups', else
  the company's default for people on or off the chart, else Cradle's.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Switch:
    """One switch row: on or off, and who set it."""

    on: bool
    set_by: str


@dataclass(frozen=True)
class Wanted:
    """What a person's buddy should be now."""

    live: bool
    paused_by: Switch | None = None


def effective_switch(own: Switch | None, groups: Iterable[Switch]) -> Switch | None:
    """The switch that decides for this person — their own, else an off group's,
    else an on group's, else none."""
    if own is not None:
        return own
    group_switches = list(groups)
    for switch in group_switches:
        if not switch.on:
            return switch
    return group_switches[0] if group_switches else None


def wanted(on_chart: bool, switch: Switch | None, has_buddy: bool) -> Wanted:
    """Whether a person should have a live buddy, and the switch pausing it."""
    off = switch if switch is not None and not switch.on else None
    if on_chart:
        return Wanted(live=True, paused_by=off)
    if switch is not None and switch.on:
        return Wanted(live=True)
    if off is not None and has_buddy:
        return Wanted(live=True, paused_by=off)
    return Wanted(live=False)


@dataclass(frozen=True)
class Budgets:
    """The calls-a-day figures that could apply to one person."""

    own: int | None
    groups: tuple[int, ...]
    company: int | None


def calls_per_day(budgets: Budgets, default: int) -> int:
    """The most specific figure: the person's, the lowest group's, the company's,
    Cradle's default."""
    if budgets.own is not None:
        return budgets.own
    if budgets.groups:
        return min(budgets.groups)
    return budgets.company if budgets.company is not None else default
