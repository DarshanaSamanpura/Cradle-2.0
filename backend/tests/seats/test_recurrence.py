"""When schedules run — agent/seats/recurrence.py (CRADLE-DECISIONS.md #55)."""

from __future__ import annotations

import time
from datetime import UTC, datetime

import pytest

from agent.seats import recurrence as r

NOW = datetime(2026, 10, 8, 7, 33, tzinfo=UTC)  # a Thursday


def _parse(rule: str | None = None, at: str | None = None, tz: str = "Asia/Colombo",
           minutes: int = 15) -> r.When:
    return r.parse(rule, at, tz, now=NOW, min_interval_minutes=minutes)


def _runs(when: r.When, n: int = 3) -> list[str]:
    return [d.isoformat() for d in r.occurrences(when, NOW, n)]


def test_every_monday_at_eight_in_colombo() -> None:
    when = _parse("FREQ=WEEKLY;BYDAY=MO;BYHOUR=8")
    assert when.rule == "FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;BYMINUTE=0"  # "at 8" is 08:00
    assert _runs(when) == ["2026-10-12T02:30:00+00:00", "2026-10-19T02:30:00+00:00",
                           "2026-10-26T02:30:00+00:00"]
    assert r.describe(when) == "every week on Monday at 08:00 (Asia/Colombo)"


def test_the_first_of_each_month_and_the_last_friday() -> None:
    assert _runs(_parse("FREQ=MONTHLY;BYMONTHDAY=1;BYHOUR=9"), 2) == [
        "2026-11-01T03:30:00+00:00", "2026-12-01T03:30:00+00:00"]
    assert _runs(_parse("FREQ=MONTHLY;BYDAY=-1FR;BYHOUR=17"), 1) == ["2026-10-30T11:30:00+00:00"]
    assert _runs(_parse("RRULE:FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=29"), 1)[0].startswith("2028-02-29")


def test_wall_clock_time_holds_across_a_daylight_saving_change() -> None:
    when = _parse("FREQ=DAILY;BYHOUR=8", tz="Europe/London")
    runs = r.occurrences(when, datetime(2026, 10, 23, 12, 0, tzinfo=UTC), 2)  # clocks go back on the 25th
    assert [d.astimezone(r.zone("Europe/London")).hour for d in runs] == [8, 8]
    assert [d.hour for d in runs] == [7, 8]  # BST, then GMT


def test_a_one_off_time_is_wall_clock_in_its_zone() -> None:
    when = _parse(at="2026-10-08T16:00")
    assert when.at == datetime(2026, 10, 8, 10, 30, tzinfo=UTC)
    assert r.next_after(when, NOW) == when.at
    assert r.next_after(when, when.at) is None
    assert r.describe(when) == "once, Thursday 08 October 2026 at 16:00 (Asia/Colombo)"
    assert _parse(at="2026-10-08T16:00:00+00:00").at == datetime(2026, 10, 8, 16, tzinfo=UTC)


@pytest.mark.parametrize(("rule", "at", "reason"), [
    (None, None, "either a recurrence rule or a single time"),
    ("FREQ=DAILY", "2026-10-09T09:00", "either a recurrence rule or a single time"),
    (None, "2026-10-08T12:00", "already passed"),  # 06:30 UTC, before NOW
    (None, "tomorrow", "is not a time"),
    ("FREQ=MINUTELY", None, "by the minute"),
    ("FREQ=DAILY;DTSTART=20200101T000000", None, "DTSTART"),
    ("FREQ=HOURLY;INTERVAL=0", None, "INTERVAL is between 1"),
    ("BYDAY=MO", None, "needs FREQ"),
    ("FREQ=DAILY;BYYEARDAY=40", None, "not BYYEARDAY"),
    ("FREQ=MONTHLY;BYDAY=6MO", None, "between the 1st and the 5th"),
    ("FREQ=WEEKLY;BYDAY=XX", None, "is not a weekday"),
    ("FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=30", None, "would never run"),
    ("FREQ=DAILY;UNTIL=20200101T000000", None, "within ten years"),
    ("FREQ=DAILY;BYHOUR=25", None, "cannot be read"),
    ("FREQ=DAILY\nFREQ=WEEKLY", None, "one line"),
])
def test_what_cannot_be_scheduled(rule: str | None, at: str | None, reason: str) -> None:
    with pytest.raises(r.InvalidRule, match=reason):
        _parse(rule, at)


def test_the_minimum_interval_and_the_zone_name() -> None:
    with pytest.raises(r.InvalidRule, match="more often than every 90 minutes"):
        _parse("FREQ=HOURLY", minutes=90)
    assert _parse("FREQ=HOURLY;INTERVAL=2", minutes=90).rule == "FREQ=HOURLY;INTERVAL=2"
    with pytest.raises(r.InvalidRule, match="not a time zone"):
        _parse("FREQ=DAILY", tz="Mars/Olympus")


@pytest.mark.parametrize("rule", ["FREQ=HOURLY;BYMONTH=2;BYMONTHDAY=30",
                                  "FREQ=DAILY;BYMONTH=4;BYMONTHDAY=31"])
def test_a_rule_that_can_never_run_is_refused_at_once(rule: str) -> None:
    started = time.monotonic()
    with pytest.raises(r.InvalidRule):
        _parse(rule)
    assert time.monotonic() - started < 1  # the library would search towards 9999


def test_describing_less_common_rules() -> None:
    assert r.describe(_parse("FREQ=DAILY;INTERVAL=2;BYHOUR=7,19")) == (
        "every 2 days at 07:00, 19:00 (Asia/Colombo)")
    assert r.describe(_parse("FREQ=MONTHLY;BYMONTHDAY=1")) == (
        "every month on day 1 of the month (Asia/Colombo)")


def test_an_until_in_utc_is_the_same_moment_in_the_schedules_zone() -> None:
    """``UNTIL=…Z`` is RFC 5545's own form and what models write; dateutil refuses
    it beside a naive start, so it is read as the moment it names (#74)."""
    # Monday 19 Oct 02:30Z is 08:00 in Colombo; an UNTIL one second later keeps that run.
    when = _parse("FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;UNTIL=20261019T023001Z")
    assert _runs(when, 5) == ["2026-10-12T02:30:00+00:00", "2026-10-19T02:30:00+00:00"]
    # One second before it, that run is gone: the UNTIL is a moment, not a wall time.
    early = _parse("FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;UNTIL=20261019T022959Z")
    assert _runs(early, 5) == ["2026-10-12T02:30:00+00:00"]
