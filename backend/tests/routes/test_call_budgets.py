"""Every agent call counts — the built-in ``calls`` metric (CRADLE-DECISIONS.md #65;
the pilot's F25).

AP Chasing may read invoices (no ledger of its own) and email suppliers
(``messages_sent``); AP Payment Preparation prepares runs and must ask before
annotating an invoice.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz import Principal, requires
from agent.authz.conditions import validate
from agent.authz.facts import known_facts
from agent.authz.limits import known_metrics, reserve
from agent.authz.permissions import Permissions
from agent.services.inbox._budgets import raise_budget_warnings
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_agent_seat_routes import _delegate
from tests.routes.test_authz_routes import _sql
from tests.routes.test_budgets_and_facts import _budget, _send, chasing  # noqa: F401
from tests.routes.test_org_chart_routes import _until


def _calls(url: str, seat: str, metric: str = "calls") -> float:
    rows = _sql(url, "SELECT amount FROM seat_ledger WHERE seat_id = %s AND metric = %s "
                     "AND period = 'day'", seat, metric)
    return float(rows[0]["amount"]) if rows else 0.0


def _call(org: dict[str, Any], seat: str, tool: str, **args: Any) -> Any:
    adapter: AgentAdapter = org["adapter"]
    return adapter.call(adapter.principal(org[seat]["agent_id"]), tool, args)


@pytest.fixture
def reading(per_user_client: TestClient, chasing: dict[str, Any]) -> dict[str, Any]:  # noqa: F811
    """AP Chasing may also read invoices."""
    _delegate(per_user_client, chasing["people"]["alice"], chasing["chasing"]["id"],
              "example_invoice:read")
    _until(lambda: _call(chasing, "chasing", "read_invoice", invoice_id="4471").ok)
    return chasing


def test_every_agent_call_adds_one_call(reading: dict[str, Any], postgres_url: str) -> None:
    seat = reading["chasing"]["id"]
    calls, sent = _calls(postgres_url, seat), _calls(postgres_url, seat, "messages_sent")
    assert _call(reading, "chasing", "read_invoice", invoice_id="4471").ok  # declares no ledger
    assert _send(reading, "acme").ok                                       # declares its own
    assert _calls(postgres_url, seat) == calls + 2
    assert _calls(postgres_url, seat, "messages_sent") == sent + 1


def test_a_calls_budget_warns_then_stops_the_seat(
        per_user_client: TestClient, reading: dict[str, Any], postgres_url: str) -> None:
    c, alice, seat = per_user_client, reading["people"]["alice"], reading["chasing"]["id"]
    used = _calls(postgres_url, seat)
    assert _budget(c, alice, seat, used + 2, warn_at=0.5, metric="calls").status_code == 200
    _until(lambda: bool(reading["adapter"].principal(reading["chasing"]["agent_id"])
                        .permissions.budgets))

    assert _call(reading, "chasing", "read_invoice", invoice_id="4471").ok  # past the warning
    assert raise_budget_warnings() >= 1
    titles = [i["title"] for i in c.get("/api/inbox", headers=alice).json()["items"]]
    assert any(t.startswith("AP Chasing has used") and t.endswith("of its daily calls budget")
               for t in titles), titles

    assert _call(reading, "chasing", "read_invoice", invoice_id="4472").ok  # at the cap
    stopped = _call(reading, "chasing", "read_invoice", invoice_id="4473")
    assert (stopped.ok, stopped.error) == (False, "sent_to_owner")
    assert _calls(postgres_url, seat) == used + 2  # the refused call is not counted


def test_a_call_that_does_not_run_is_not_counted(per_user_client: TestClient,
                                                 inbox_org: dict[str, Any],
                                                 postgres_url: str) -> None:
    seat = inbox_org["payments"]["id"]
    before = _calls(postgres_url, seat)
    asked = _call(inbox_org, "payments", "annotate_invoice", invoice_id="4471", note="check")
    assert (asked.ok, asked.error) == (False, "sent_to_owner")  # waits for a person
    assert _call(inbox_org, "payments", "prepare_payment_run", total=-5).ok is False  # raises
    assert _calls(postgres_url, seat) == before
    assert _call(inbox_org, "payments", "prepare_payment_run", total=10).ok
    assert _calls(postgres_url, seat) == before + 1


def test_a_person_is_never_counted() -> None:
    @requires("example_parcel:count_me", risk="write")
    def count_me(principal: Principal) -> None: ...

    from agent.authz.capabilities import declarations

    spec = declarations()["example_parcel:count_me"]
    person = Principal(id="00000000-0000-0000-0000-0000000000ab", kind="human",
                       permissions=Permissions(capabilities=frozenset({spec.key})))
    assert reserve(spec, count_me, person, (), {}) is None  # no database touched
    # The ledger is a seat's: an agent acting for its owner, in no seat, has none.
    unseated = Principal(id="00000000-0000-0000-0000-0000000000ac", kind="agent",
                         owner_id=person.id, permissions=person.permissions)
    assert reserve(spec, count_me, unseated, (), {}) is None


def test_calls_is_built_in_and_reserved() -> None:
    assert "calls" in known_metrics()
    assert validate("day.calls < 100", [], known_metrics(), known_facts()) == "day.calls < 100"
    with pytest.raises(ValueError, match="counted by Cradle already"):
        @requires("example_parcel:double_count", risk="write", ledger={"calls": 1})
        def double_count(principal: Principal) -> None: ...


def test_a_failed_call_is_given_back_to_the_day_it_was_counted_in(
        per_user_client: TestClient, inbox_org: dict[str, Any], postgres_url: str,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Counted at 23:59, failed at 00:00: the amounts go back to yesterday, and
    tomorrow does not start below zero (CRADLE-DECISIONS.md #73)."""
    from datetime import timedelta

    from agent.authz import ledger, limits

    seat = inbox_org["payments"]["id"]
    before = _calls(postgres_url, seat)
    real_starts, real_reserve = ledger.period_starts, limits.reserve
    midnight = {"passed": False}

    def starts(now: Any = None) -> dict[str, Any]:
        out = real_starts(now)
        return {p: d + timedelta(days=1) for p, d in out.items()} if midnight["passed"] else out

    def reserve_then_midnight(*args: Any, **kwargs: Any) -> Any:
        reservation = real_reserve(*args, **kwargs)
        midnight["passed"] = True  # the call itself runs, and fails, after midnight
        return reservation

    monkeypatch.setattr(ledger, "period_starts", starts)
    monkeypatch.setattr(limits, "reserve", reserve_then_midnight)
    assert _call(inbox_org, "payments", "prepare_payment_run", total=-5).ok is False  # raises

    assert _calls(postgres_url, seat) == before  # yesterday: counted, then given back
    tomorrow = _sql(postgres_url, "SELECT amount FROM seat_ledger WHERE seat_id = %s "
                    "AND metric = 'calls' AND period = 'day' AND period_start > CURRENT_DATE",
                    seat)
    assert tomorrow == []  # never pushed below zero
