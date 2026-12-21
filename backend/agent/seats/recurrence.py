"""When a schedule runs — RFC 5545 recurrence rules, or one time, in a time zone.

DERIVED FROM docs/reference/EVENT-DRIVEN-WORK.md §12 ("Scheduled work") and
CRADLE-DECISIONS.md #55.

A schedule says *when* in one of two ways: a recurrence rule as RFC 5545 writes
it — ``FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;BYMINUTE=0`` — or a single moment. Either is
read in an IANA time zone (``Asia/Colombo``), so "08:00 every Monday" stays
08:00 on the wall clock across a daylight-saving change. Rules are a standard
that models write reliably; ``python-dateutil`` reads them.

Everything here is pure: no database, no clock of its own (``now`` is passed in),
so the rules are tested to the minute.

The person confirms a schedule by its **next runs**, listed in their time zone,
not by a sentence a model wrote: the dates are what the system will actually do.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import islice
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dateutil.rrule import rrule, rrulestr

#: How many occurrences the interval check looks at, and how far ahead.
_CHECK_OCCURRENCES = 50
#: Parts a rule may not carry: Cradle supplies the start, and sub-minute
#: recurrences are never work an agent should be woken for.
_FORBIDDEN = re.compile(r"\b(DTSTART|BYSECOND)\b|FREQ=(SECONDLY|MINUTELY)", re.IGNORECASE)
_MAX_RULE = 300
#: How far ahead a rule is searched: nothing schedulable here waits longer than
#: this for its next run, and a far-off rule's search stops there.
_HORIZON = timedelta(days=3653)
_MAX_INTERVAL = 366
_INTERVAL = re.compile(r"\bINTERVAL=(\d+)")
#: The parts a rule may use — enough for "every Monday at 8", "the 1st of each
#: month", "weekdays at 16:00". A rule that can never occur ("30 February") makes
#: the library walk towards the year 9999 looking for one, which costs seconds to
#: minutes of CPU in a request any agent can make; with only these parts the one
#: way to write such a rule is a day and month that never meet, checked below.
_ALLOWED_PARTS = frozenset({"FREQ", "INTERVAL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYHOUR",
                            "BYMINUTE", "COUNT", "UNTIL", "WKST"})
#: The most days each month can have (February: a leap year's 29).
_MONTH_DAYS = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _parts(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in text.split(";"):
        name, sep, value = part.partition("=")
        if not sep or not name.strip():
            raise InvalidRule(f"{part!r} is not NAME=VALUE")
        out[name.strip()] = value.strip()
    return out


_NTH_WEEKDAY = re.compile(r"^([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)$")


def _require_a_real_day(parts: dict[str, str]) -> None:
    """A rule naming both months and days of the month must name a pair that
    exists — negative days (``-1``, the last) exist in every month — and an nth
    weekday is at most the fifth (or fifth-last): there is no sixth Monday."""
    for day in parts.get("BYDAY", "").split(",") if "BYDAY" in parts else ():
        match = _NTH_WEEKDAY.match(day)
        if match is None:
            raise InvalidRule(f"{day!r} is not a weekday such as MO, or 1MO for the first Monday")
        if match.group(1) is not None and not 1 <= abs(int(match.group(1))) <= 5:
            raise InvalidRule("an nth weekday is between the 1st and the 5th, or -1 to -5 "
                              "counting from the end")
    if "BYMONTH" not in parts or "BYMONTHDAY" not in parts:
        return
    try:
        months = [int(m) for m in parts["BYMONTH"].split(",")]
        days = [int(d) for d in parts["BYMONTHDAY"].split(",")]
    except ValueError:
        raise InvalidRule("BYMONTH and BYMONTHDAY take numbers") from None
    if not any(1 <= m <= 12 and (d < 0 or d <= _MONTH_DAYS[m - 1]) for m in months for d in days):
        raise InvalidRule("no month it names has the day it names, so it would never run")


class InvalidRule(ValueError):
    """A rule or time that cannot be scheduled, with the reason in plain words."""


@dataclass(frozen=True)
class When:
    """A validated ``when``: exactly one of ``rule`` and ``at``, in ``timezone``.
    ``starts`` anchors a rule: the parts it does not name (the minute, say) come
    from it."""

    timezone: str
    rule: str | None = None
    at: datetime | None = None
    starts: datetime | None = None


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        raise InvalidRule(f"{name!r} is not a time zone — use an IANA name such as "
                          "Asia/Colombo or Europe/London") from None


def _local(moment: datetime, tz: ZoneInfo) -> datetime:
    """``moment`` as naive wall-clock time in ``tz`` — what rules count in."""
    return moment.astimezone(tz).replace(tzinfo=None)


def _aware(wall: datetime, tz: ZoneInfo) -> datetime:
    return wall.replace(tzinfo=tz).astimezone(UTC)


def _recurrence(when: When, after: datetime) -> rrule:
    """The rule, bounded to ``_HORIZON`` past ``after`` so a search always ends."""
    assert when.rule is not None and when.starts is not None  # nosec B101 — callers check
    tz = zone(when.timezone)
    start = _local(when.starts, tz).replace(second=0, microsecond=0)
    try:
        parsed = rrulestr(_until_in(when.rule, tz), dtstart=start)
    except (ValueError, TypeError) as err:
        raise InvalidRule(f"the rule cannot be read: {err}") from None
    if not isinstance(parsed, rrule):
        raise InvalidRule("give one rule, not a set of rules")
    end = _local(after, tz) + _HORIZON
    until = parsed._until  # noqa: SLF001 — dateutil keeps the rule's own UNTIL here
    with warnings.catch_warnings():  # COUNT with UNTIL: RFC 5545 frowns, dateutil obliges
        warnings.simplefilter("ignore")
        return parsed.replace(until=end if until is None else min(until, end))


def occurrences(when: When, after: datetime, count: int) -> list[datetime]:
    """The next ``count`` runs strictly after ``after``, in UTC."""
    if when.at is not None:
        return [when.at] if when.at > after else []
    tz = zone(when.timezone)
    rule = _recurrence(when, after)
    out: list[datetime] = []
    wall = _local(after, tz)
    while len(out) < count:
        nxt = rule.after(wall, inc=False)
        if nxt is None:
            break
        moment = _aware(nxt, tz)
        if moment > after:  # a wall time skipped by a clock change lands earlier
            out.append(moment)
        wall = nxt
    return out


def next_after(when: When, after: datetime) -> datetime | None:
    """The first run strictly after ``after`` — None once a rule or time is spent."""
    found = occurrences(when, after, 1)
    return found[0] if found else None


def parse(rule: str | None, at: str | datetime | None, timezone: str, *, now: datetime,
          min_interval_minutes: int) -> When:
    """Validate a ``when`` for a schedule created at ``now``. Raises ``InvalidRule``."""
    if (rule is None) == (at is None):
        raise InvalidRule("give either a recurrence rule or a single time, not both")
    tz = zone(timezone)
    if at is not None:
        moment = _one_time(at, tz)
        if moment <= now:
            raise InvalidRule("that time has already passed")
        return When(timezone=tz.key, at=moment)
    text = _rule_text(rule or "")
    when = When(timezone=tz.key, rule=text, starts=now)
    runs = list(islice(occurrences(when, now, _CHECK_OCCURRENCES), _CHECK_OCCURRENCES))
    if not runs:
        raise InvalidRule("the rule does not run again within ten years")
    gaps = [b - a for a, b in zip(runs, runs[1:], strict=False)]
    if gaps and min(gaps) < timedelta(minutes=min_interval_minutes):
        raise InvalidRule(f"it would run more often than every {min_interval_minutes} minutes")
    return when


_UNTIL_UTC = re.compile(r"UNTIL=(\d{8}T\d{6})Z", re.IGNORECASE)


def _until_in(rule: str, tz: ZoneInfo) -> str:
    """``UNTIL=…Z`` — RFC 5545's own form, and what models write — as the same
    moment in the schedule's wall-clock time. Rules are computed on naive wall
    time, and dateutil refuses a UTC UNTIL beside a naive start (#74)."""
    def local(match: re.Match[str]) -> str:
        moment = datetime.strptime(match.group(1), "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        return f"UNTIL={moment.astimezone(tz):%Y%m%dT%H%M%S}"
    return _UNTIL_UTC.sub(local, rule)


def _rule_text(rule: str) -> str:
    text = rule.strip()
    if text.upper().startswith("RRULE:"):
        text = text[len("RRULE:"):]
    if not text or len(text) > _MAX_RULE or "\n" in text:
        raise InvalidRule("a rule is one line, such as FREQ=WEEKLY;BYDAY=MO;BYHOUR=8;BYMINUTE=0")
    if _FORBIDDEN.search(text):
        raise InvalidRule("a rule may not set DTSTART or seconds, or repeat by the minute "
                          "or second")
    interval = _INTERVAL.search(text.upper())
    if interval is not None and not 1 <= int(interval.group(1)) <= _MAX_INTERVAL:
        raise InvalidRule(f"INTERVAL is between 1 and {_MAX_INTERVAL}")
    if not re.search(r"\bFREQ=", text, re.IGNORECASE):
        raise InvalidRule("a rule needs FREQ — DAILY, WEEKLY, MONTHLY or YEARLY (or HOURLY)")
    text = text.upper()
    parts = _parts(text)
    if unknown := sorted(set(parts) - _ALLOWED_PARTS):
        raise InvalidRule(f"a rule here may use only {', '.join(sorted(_ALLOWED_PARTS))} — "
                          f"not {', '.join(unknown)}")
    _require_a_real_day(parts)
    # "At 8" means 08:00, not 08:<whatever minute the schedule was created>.
    if "BYHOUR=" in text and "BYMINUTE=" not in text:
        text += ";BYMINUTE=0"
    return text


def _one_time(at: str | datetime, tz: ZoneInfo) -> datetime:
    """An aware moment from an ISO time; a time without an offset is wall-clock time
    in the schedule's zone."""
    if isinstance(at, str):
        try:
            moment = datetime.fromisoformat(at.strip())
        except ValueError:
            raise InvalidRule(f"{at!r} is not a time — use 2026-10-09T16:00") from None
    else:
        moment = at
    if moment.tzinfo is None:
        return _aware(moment.replace(second=0, microsecond=0), tz)
    return moment.astimezone(UTC)


_DAYS = {"MO": "Monday", "TU": "Tuesday", "WE": "Wednesday", "TH": "Thursday",
         "FR": "Friday", "SA": "Saturday", "SU": "Sunday"}
_UNITS = {"YEARLY": "year", "MONTHLY": "month", "WEEKLY": "week", "DAILY": "day",
          "HOURLY": "hour"}


def describe(when: When) -> str:
    """A short plain sentence — a label beside the next runs, never instead of them."""
    tz = zone(when.timezone)
    if when.at is not None:
        return f"once, {_local(when.at, tz):%A %d %B %Y at %H:%M} ({when.timezone})"
    parts = dict(p.split("=", 1) for p in (when.rule or "").split(";") if "=" in p)
    unit = _UNITS.get(parts.get("FREQ", ""), "time")
    interval = parts.get("INTERVAL", "1")
    sentence = f"every {unit}" if interval == "1" else f"every {interval} {unit}s"
    if "BYDAY" in parts:
        days = [_DAYS.get(d[-2:], d) for d in parts["BYDAY"].split(",")]
        sentence += " on " + ", ".join(days)
    if "BYMONTHDAY" in parts:
        sentence += f" on day {parts['BYMONTHDAY']} of the month"
    if "BYHOUR" in parts:
        minute = parts.get("BYMINUTE", "0").split(",")[0]
        hours = ", ".join(f"{int(h):02d}:{int(minute):02d}" for h in parts["BYHOUR"].split(","))
        sentence += f" at {hours}"
    return f"{sentence} ({when.timezone})"
