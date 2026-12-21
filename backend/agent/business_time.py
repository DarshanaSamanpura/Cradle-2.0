"""The organization's clock — its time zone, its "now" and its "today".

DERIVED FROM docs/decisions/CRADLE-DECISIONS.md #71 and #72.

``BUSINESS_TIMEZONE`` (an IANA name, UTC unless set) is where the organization's
day, week and month start. Startup calls ``configure`` once; everything that
cuts a day reads it here — agent budgets (``authz/ledger.py``), what an agent is
told the time is (``runtime/session.py``) — and so does a project's own code: a
project asks this module for "today", never ``date.today()`` or the database's
``current_date``, so that changing the setting moves everything together.

One zone for the deployment; a tenant of its own zone is not built.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, tzinfo
from zoneinfo import ZoneInfo

_zone: tzinfo = UTC
_name = "UTC"


def configure(timezone: str) -> None:
    """Use ``timezone`` (an IANA name). Set once at startup from settings."""
    global _zone, _name
    _zone, _name = ZoneInfo(timezone), timezone


def zone() -> tzinfo:
    return _zone


def zone_name() -> str:
    return _name


def now() -> datetime:
    """The current moment, as the organization's wall-clock time."""
    return datetime.now(UTC).astimezone(_zone)


def today() -> date:
    return now().date()


def as_instant(value: datetime | date) -> datetime:
    """A moment from a project's value, as aware UTC — how Cradle reads a pile's
    "since" (#74). With a zone: that moment. Without one: the organization's
    wall-clock time, as everywhere else a time has no zone. A date: the start of
    that day here."""
    if not isinstance(value, datetime):
        value = datetime(value.year, value.month, value.day)
    if value.tzinfo is None:
        value = value.replace(tzinfo=_zone)
    return value.astimezone(UTC)


def describe(moment: datetime) -> str:
    """A moment for a person: ``2026-10-12 22:00 (Asia/Colombo)``."""
    return f"{moment.astimezone(_zone):%Y-%m-%d %H:%M} ({_name})"


def describe_now(moment: datetime | None = None) -> str:
    """What an agent is told: ``Monday 12 October 2026, 22:00 (Asia/Colombo)``."""
    local = (moment or datetime.now(UTC)).astimezone(_zone)
    return f"{local:%A} {local.day} {local:%B %Y, %H:%M} ({_name})"
