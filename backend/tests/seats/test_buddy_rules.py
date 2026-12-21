"""Who has a buddy, whether it is paused, its calls a day (CRADLE-DECISIONS.md #114)."""

from __future__ import annotations

from agent.seats.buddy_rules import (
    Budgets,
    Switch,
    Wanted,
    calls_per_day,
    effective_switch,
    wanted,
)

ON, OFF = Switch(True, "admin-1"), Switch(False, "admin-2")


def test_a_persons_own_switch_beats_their_groups() -> None:
    assert effective_switch(ON, [OFF]) == ON
    assert effective_switch(OFF, [ON]) == OFF


def test_among_groups_off_wins_and_none_means_no_switch() -> None:
    assert effective_switch(None, [ON, OFF, ON]) == OFF
    assert effective_switch(None, [ON]) == ON
    assert effective_switch(None, []) is None


def test_on_the_chart_a_buddy_is_live_and_paused_only_when_switched_off() -> None:
    assert wanted(True, None, False) == Wanted(live=True)
    assert wanted(True, ON, True) == Wanted(live=True)
    assert wanted(True, OFF, True) == Wanted(live=True, paused_by=OFF)


def test_off_the_chart_only_while_switched_on_and_paused_not_removed() -> None:
    assert wanted(False, None, False) == Wanted(live=False)
    assert wanted(False, ON, False) == Wanted(live=True)
    assert wanted(False, OFF, False) == Wanted(live=False)  # never had one: none opened
    assert wanted(False, OFF, True) == Wanted(live=True, paused_by=OFF)  # memory kept
    assert wanted(False, None, True) == Wanted(live=False)  # left the chart: retired


def test_calls_a_day_the_most_specific_wins() -> None:
    assert calls_per_day(Budgets(own=20, groups=(100, 10), company=500), 300) == 20
    assert calls_per_day(Budgets(own=None, groups=(100, 10), company=500), 300) == 10
    assert calls_per_day(Budgets(own=None, groups=(), company=500), 300) == 500
    assert calls_per_day(Budgets(own=None, groups=(), company=None), 300) == 300
    assert calls_per_day(Budgets(own=0, groups=(), company=None), 300) == 0
