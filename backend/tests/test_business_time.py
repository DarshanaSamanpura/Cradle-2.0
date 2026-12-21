"""The organization's clock — agent/business_time.py (CRADLE-DECISIONS.md #72, #74)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from agent import business_time

#: 00:30 on Monday 12 October in Colombo — still Sunday in UTC.
SUNDAY_IN_UTC = datetime(2026, 10, 11, 19, 0, tzinfo=UTC)


@pytest.fixture
def colombo() -> None:
    business_time.configure("Asia/Colombo")  # conftest puts UTC back


def test_utc_unless_configured() -> None:
    assert business_time.zone_name() == "UTC"
    assert business_time.describe_now(SUNDAY_IN_UTC) == "Sunday 11 October 2026, 19:00 (UTC)"


@pytest.mark.usefixtures("colombo")
def test_now_and_today_are_the_organizations() -> None:
    assert business_time.describe_now(SUNDAY_IN_UTC) == "Monday 12 October 2026, 00:30 (Asia/Colombo)"
    assert business_time.describe(SUNDAY_IN_UTC) == "2026-10-12 00:30 (Asia/Colombo)"
    assert business_time.now().utcoffset() == timedelta(hours=5, minutes=30)
    assert business_time.today() == business_time.now().date()


@pytest.mark.usefixtures("colombo")
def test_a_piles_since_is_read_in_the_organizations_zone() -> None:
    """With a zone: that moment. Without: Colombo wall time. A date: the start of
    that day in Colombo. Always aware UTC out."""
    plus_one = timezone(timedelta(hours=1))
    assert business_time.as_instant(datetime(2026, 10, 12, 10, 0, tzinfo=plus_one)) == \
        datetime(2026, 10, 12, 9, 0, tzinfo=UTC)
    assert business_time.as_instant(datetime(2026, 10, 12, 0, 30)) == SUNDAY_IN_UTC
    assert business_time.as_instant(date(2026, 10, 12)) == datetime(2026, 10, 11, 18, 30, tzinfo=UTC)
