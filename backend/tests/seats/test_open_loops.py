"""Open loops rendered for the agent (CRADLE-DECISIONS.md #87)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from agent import business_time
from agent.seats import open_loops as mod
from agent.seats.open_loops import NOTHING, RULE, OpenLoop, render_open_loops

NOW = datetime(2026, 10, 18, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _utc() -> None:
    business_time.configure("UTC")


def test_nothing_open_says_so() -> None:
    assert render_open_loops([], "part_request:7", NOW) == NOTHING


def test_the_woken_cases_loops_come_first_and_each_kind_reads_plainly() -> None:
    loops = [
        OpenLoop("confirmation", "invoice:9", "Send invoice 9", since=NOW - timedelta(hours=3)),
        OpenLoop("question", "part_request:7", "Quantity looks wrong",
                 since=NOW - timedelta(minutes=31)),
        OpenLoop("outside", "estimate:4", "customer to approve",
                 since=NOW - timedelta(hours=1), due=NOW + timedelta(hours=47)),
        OpenLoop("schedule", "org_schedule:1", "Chase the supplier", due=NOW + timedelta(days=1)),
        OpenLoop("repeating", "org_schedule:2", "Daily summary", due=NOW + timedelta(hours=8)),
        OpenLoop("stuck", "job:3", "job:3 has waited over 4 hours", since=NOW),
        OpenLoop("vacancy", None, "Something else", since=NOW - timedelta(days=2)),
    ]
    text = render_open_loops(loops, "part_request:7", NOW)
    lines = text.splitlines()

    assert lines[0] == ('- This case (part_request:7): You asked your owner 31 minutes ago: '
                        '"Quantity looks wrong".')
    assert ('- invoice:9: Waiting for your owner\'s approval 3 hours ago: "Send invoice 9".'
            in lines)
    assert ("- estimate:4: waiting on someone outside (customer to approve) until "
            "2026-10-20 08:00 (UTC); you are not woken for it before then.") in lines
    assert '- you scheduled "Chase the supplier"; it runs 2026-10-19 09:00 (UTC).' in lines
    assert '- you scheduled "Daily summary"; it next runs 2026-10-18 17:00 (UTC).' in lines
    assert "Your owner was told this has waited too long for you just now" in text
    assert '- Open with your owner 2 days ago: "Something else".' in lines
    assert lines[-1] == RULE


def test_a_long_list_is_cut_with_a_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "MAX_LOOPS", 2)
    loops = [OpenLoop("question", f"case:{n}", f"Q{n}", since=NOW) for n in range(5)]
    lines = render_open_loops(loops, None, NOW).splitlines()
    assert lines[:2] == ['- case:0: You asked your owner just now: "Q0".',
                         '- case:1: You asked your owner just now: "Q1".']
    assert lines[2] == "- and 3 more."


def test_long_titles_are_shortened_and_odd_times_survive() -> None:
    long = OpenLoop("question", None, "word " * 60, since=None)
    text = render_open_loops([long, OpenLoop("outside", "x:1", "", due=None)], None, NOW)
    assert "You asked your owner earlier:" in text and "…" in text
    assert "(no reason given) until some time" in text
    assert mod._ago(NOW + timedelta(minutes=5), NOW) == "just now"  # a clock running ahead
    assert mod._ago(NOW - timedelta(days=1), NOW) == "1 day ago"
