"""Capabilities that work outside the system — reserve, act, record
(CRADLE-DECISIONS.md #47, #63; the pilot's F22).

AP Chasing (under Alice) is pre-authorized to message suppliers; that capability
is ``external`` with a ``messages_sent`` ledger, so every call counts.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent import transactions
from agent.authz import Principal, capabilities, requires
from agent.authz.permissions import Permissions
from scripts import audit_authz, register_functions
from tests.fixtures.services import ap
from tests.routes.test_authz_routes import _sql
from tests.routes.test_budgets_and_facts import _budget, _send, chasing  # noqa: F401


@pytest.fixture
def hooks() -> Iterator[list[Any]]:
    yield ap.ON_SEND
    ap.ON_SEND.clear()


def _sent_today(url: str, seat: str) -> float:
    rows = _sql(url, "SELECT amount FROM seat_ledger WHERE seat_id = %s AND metric = "
                     "'messages_sent' AND period = 'day'", seat)
    return float(rows[0]["amount"]) if rows else 0.0


def test_nothing_is_held_while_the_outside_call_runs(
        chasing: dict[str, Any], hooks: list[Any], postgres_url: str) -> None:  # noqa: F811
    seat = chasing["chasing"]["id"]
    seen: dict[str, Any] = {}

    def look() -> None:
        seen["connection"] = transactions.holds_connection()
        with psycopg.connect(postgres_url, row_factory=dict_row) as other, other.cursor() as cur:
            cur.execute("SELECT 1 FROM seat_ledger WHERE seat_id = %s FOR UPDATE NOWAIT", (seat,))
            seen["locked_rows"] = len(cur.fetchall())  # NOWAIT raises if anyone holds them

    hooks.append(look)
    assert _send(chasing, "globex").ok
    assert seen == {"connection": False, "locked_rows": seen["locked_rows"]}
    assert seen["locked_rows"] >= 1  # the rows exist; nobody held them during the call


def test_the_budget_still_holds(per_user_client: TestClient, chasing: dict[str, Any],  # noqa: F811
                                postgres_url: str) -> None:
    c, alice, seat = per_user_client, chasing["people"]["alice"], chasing["chasing"]["id"]
    before = _sent_today(postgres_url, seat)
    assert _budget(c, alice, seat, cap=before + 1).status_code in (200, 204)
    from tests.routes.test_org_chart_routes import _until

    _until(lambda: bool(chasing["adapter"].principal(chasing["chasing"]["agent_id"])
                        .permissions.budgets))
    assert _send(chasing, "acme").ok
    refused = _send(chasing, "acme")
    assert refused.error == "sent_to_owner"
    assert _sent_today(postgres_url, seat) == before + 1


def test_a_failed_outside_call_gives_its_count_back(
        chasing: dict[str, Any], hooks: list[Any], postgres_url: str) -> None:  # noqa: F811
    seat = chasing["chasing"]["id"]
    before = _sent_today(postgres_url, seat)

    def fail() -> None:
        assert _sent_today(postgres_url, seat) == before + 1  # reserved, and committed
        raise RuntimeError("mail server down")

    hooks.append(fail)
    with pytest.raises(RuntimeError, match="mail server down"):
        _send(chasing, "acme")
    assert _sent_today(postgres_url, seat) == before


# ── The journal: after the call for outside capabilities, with it otherwise ──


def _person(*keys: str) -> Principal:
    return Principal(id="00000000-0000-0000-0000-0000000000aa", kind="human",
                     permissions=Permissions(capabilities=frozenset(keys)))


@pytest.fixture
def scratch() -> Iterator[None]:
    saved = dict(capabilities._DECLARATIONS)
    yield
    capabilities._DECLARATIONS.clear()
    capabilities._DECLARATIONS.update(saved)


def _journal(url: str, case_ref: str) -> list[str]:
    return [r["capability"] for r in _sql(
        url, "SELECT capability FROM case_journal WHERE case_ref = %s", case_ref)]


def test_an_outside_call_runs_with_no_transaction_and_is_journalled_after(
        per_user_client: TestClient, postgres_url: str, scratch: None) -> None:
    seen: list[bool] = []

    @requires("example_parcel:read_label", risk="read", entity="parcel_id", outside=True)
    def read_label(principal: Principal, parcel_id: str) -> dict[str, str]:
        seen.append(transactions.holds_connection())  # e.g. a vision model reading a photo
        return {"id": parcel_id}

    assert capabilities.declarations()["example_parcel:read_label"].outside is True
    read_label(_person("example_parcel:read_label"), "p-1")
    assert seen == [False]
    assert _journal(postgres_url, "example_parcel:p-1") == []  # a read is never journalled

    @requires("example_parcel:send_notice", risk="external", entity="parcel_id")
    def send_notice(principal: Principal, parcel_id: str) -> dict[str, str]:
        seen.append(transactions.holds_connection())
        return {"id": parcel_id}

    assert capabilities.declarations()["example_parcel:send_notice"].outside is True  # implied
    send_notice(_person("example_parcel:send_notice"), "p-2")
    assert seen == [False, False]
    assert _journal(postgres_url, "example_parcel:p-2") == ["example_parcel:send_notice"]


def test_an_ordinary_write_keeps_its_journal_in_its_transaction(
        per_user_client: TestClient, postgres_url: str, scratch: None) -> None:
    @requires("example_parcel:label", risk="write", entity="parcel_id")
    def label(principal: Principal, parcel_id: str) -> dict[str, str]:
        assert transactions.holds_connection() is False  # the unit takes it lazily…
        transactions.connection()
        assert transactions.holds_connection() is True  # …and it is one transaction
        raise RuntimeError("rolled back")

    with pytest.raises(RuntimeError):
        label(_person("example_parcel:label"), "p-3")
    assert _journal(postgres_url, "example_parcel:p-3") == []


# ── Task 9g and the registry ────────────────────────────────────────


def _audit(source: str) -> list[str]:
    return audit_authz.check_outside_is_not_transactional({"agent/services/x.py": source})


@pytest.mark.parametrize(("decorators", "fails"), [
    ('@requires("a:b", risk="external")\n@transactional', True),
    ('@requires("a:b", risk="read", outside=True)\n@transactional', True),
    ('@requires("a:b", risk="external")', False),
    ('@requires("a:b", risk="write")\n@transactional', False),
])
def test_task_9g(decorators: str, fails: bool) -> None:
    failures = _audit(f"{decorators}\ndef f(principal): ...\n")
    assert bool(failures) is fails
    if fails:
        assert failures[0].startswith("Task 9g")


def _declared(source: str) -> dict[str, Any]:
    call = ast.parse(source).body[0].decorator_list[0]  # type: ignore[attr-defined]
    return register_functions._declaration(call, "m.f")


def test_the_registry_records_it() -> None:
    assert _declared('@requires("a:b", risk="read", outside=True)\ndef f(): ...')["outside"]
    assert _declared('@requires("a:b", risk="external")\ndef f(): ...')["outside"] is True
    assert "outside" not in _declared('@requires("a:b", risk="write")\ndef f(): ...')
