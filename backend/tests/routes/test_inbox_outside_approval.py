"""An approved outside call runs with nothing held (CRADLE-DECISIONS.md #76).

AP Chasing (under Alice) asks before messaging a supplier — ``external``, not
pre-authorized here — so the item's proposal is an outside call. Approving it,
by button or by message, runs the call after the decision commits: no pool
connection, and the item itself lockable by anyone else, until it reports back.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from agent import approval_classifier, transactions
from tests.fixtures.services import ap
from tests.routes.test_authz_routes import _sql
from tests.routes.test_inbox import _call, _decide
from tests.routes.test_inbox_messages import _say


@pytest.fixture
def hooks() -> Iterator[list[Any]]:
    yield ap.ON_SEND
    ap.ON_SEND.clear()


@pytest.fixture
def _classifier() -> Iterator[None]:
    approval_classifier.install(lambda _text: "approve")
    yield
    approval_classifier.install(None)


def _ask(org: dict[str, Any]) -> str:
    asked = _call(org["adapter"], org["chasing"], "send_supplier_message",
                  supplier="acme", text="Where is the PO?")
    assert asked.error == "sent_to_owner"
    return str(asked.item_id)


def _look(url: str, item: str, seen: list[Any]) -> Any:
    def look() -> None:
        with psycopg.connect(url) as other, other.cursor() as cur:
            cur.execute("SELECT running_since IS NOT NULL FROM inbox_items WHERE id = %s "
                        "FOR UPDATE NOWAIT", (item,))  # NOWAIT raises if the item is locked
            row = cur.fetchone()
            other.rollback()
        seen.append((transactions.holds_connection(), row[0] if row else None))
    return look


def _detail(c: TestClient, auth: dict[str, str], item: str) -> dict[str, Any]:
    return c.get(f"/api/inbox/{item}", headers=auth).json()


def test_approving_runs_the_call_with_nothing_held(
    per_user_client: TestClient, inbox_org: dict[str, Any], hooks: list[Any],
    postgres_url: str,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    item, seen = _ask(inbox_org), []
    hooks.append(_look(postgres_url, item, seen))

    approved = _decide(c, alice, item, "approve", version=1)

    assert approved.status_code == 200, approved.text
    assert approved.json()["state"] == "approved"
    assert seen == [(False, True)]  # no connection; item unlocked, and marked running
    detail = _detail(c, alice, item)
    assert detail["running_since"] is None
    assert [x["outcome"] for x in detail["executions"]] == ["succeeded"]


def test_approving_by_message_runs_it_with_nothing_held(
    per_user_client: TestClient, inbox_org: dict[str, Any], hooks: list[Any],
    postgres_url: str, _classifier: None,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    item, seen = _ask(inbox_org), []
    hooks.append(_look(postgres_url, item, seen))

    said = _say(c, alice, item, "yes, send it", 1)

    assert said.status_code == 201, said.text
    assert (said.json()["verdict"], said.json()["state"]) == ("approve", "approved")
    assert seen == [(False, True)]
    executions = _sql(postgres_url, "SELECT approved_by_message FROM inbox_executions "
                                    "WHERE item_id = %s", item)
    assert executions == [{"approved_by_message": said.json()["seq"]}]


def test_a_failed_outside_call_is_recorded_and_the_item_stays_open(
    per_user_client: TestClient, inbox_org: dict[str, Any], hooks: list[Any],
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    item = _ask(inbox_org)

    def down() -> None:
        raise RuntimeError("mail server down")

    hooks.append(down)
    with pytest.raises(RuntimeError, match="mail server down"):
        _decide(c, alice, item, "approve", version=1)

    detail = _detail(c, alice, item)
    assert (detail["state"], detail["running_since"]) == ("open", None)
    assert [(x["outcome"], x["failure"]) for x in detail["executions"]] == [
        ("failed", "RuntimeError: mail server down")]
    hooks.clear()
    assert _decide(c, alice, item, "approve", version=1).json()["state"] == "approved"


def test_a_run_that_never_reported_back_cannot_be_approved_again(
    per_user_client: TestClient, inbox_org: dict[str, Any], postgres_url: str,
    _classifier: None,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    item = _ask(inbox_org)
    with psycopg.connect(postgres_url) as conn:  # the process stopped mid-run
        conn.execute("UPDATE inbox_items SET running_since = now() WHERE id = %s", (item,))

    again = _decide(c, alice, item, "approve", version=1)
    assert again.status_code == 409 and "not reported back" in again.text
    assert _decide(c, alice, item, "correct", version=1,
                   arguments={"supplier": "acme", "text": "PO?"}).status_code == 409
    said = _say(c, alice, item, "send it", 1).json()
    assert (said["state"], said["running"]) == ("open", True)
    revised = inbox_org["adapter"].call(
        inbox_org["adapter"].principal(inbox_org["chasing"]["agent_id"]), "reply_to_owner",
        {"item_id": item, "body": "shorter?", "arguments": {"supplier": "acme", "text": "PO"}})
    assert not revised.ok and "cannot be revised" in str(revised.detail)
    assert _sql(postgres_url, "SELECT count(*) AS n FROM inbox_executions WHERE item_id = %s",
                item) == [{"n": 0}]

    assert _decide(c, alice, item, "take_over", note="I'll call them").json()["state"] == \
        "taken_over"


def test_an_item_closed_while_its_run_was_going_keeps_its_state(
    per_user_client: TestClient, inbox_org: dict[str, Any], hooks: list[Any],
    postgres_url: str,
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    item = _ask(inbox_org)

    def cancelled_meanwhile() -> None:
        with psycopg.connect(postgres_url) as conn:
            conn.execute("UPDATE inbox_items SET state = 'cancelled', resolved_at = now() "
                         "WHERE id = %s", (item,))

    hooks.append(cancelled_meanwhile)
    decided = _decide(c, alice, item, "approve", version=1).json()

    assert decided["state"] == "cancelled"
    detail = _detail(c, alice, item)
    assert [x["outcome"] for x in detail["executions"]] == ["succeeded"]
    assert detail["messages"][-1]["body"] == "The approved run of version 1 succeeded"
