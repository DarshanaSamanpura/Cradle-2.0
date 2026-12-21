"""No connection, lock or transaction is held while a model answers (CRADLE-DECISIONS.md #47).

The stand-in model checks from inside its own call: that the request holds no
pool connection, and — for approval by message — that another session can lock
the very inbox item being decided, with NOWAIT, so a held row lock would fail
the test at once instead of making it slow.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from agent import approval_classifier, setup_assistant, transactions
from agent.setup_assistant import Reply, SetupContext, Turn
from tests.routes.test_inbox_messages import _release
from tests.routes.test_inbox_messages import _say as _say_in_item
from tests.routes.test_setup_assistant import _say


@pytest.fixture
def _uninstall() -> Iterator[None]:
    yield
    setup_assistant.install(None)
    approval_classifier.install(None)


def test_the_setup_assistant_answers_with_nothing_held(
    per_user_client: TestClient, inbox_org: dict[str, Any], _uninstall: None,
) -> None:
    observed: list[bool] = []

    def assistant(_context: SetupContext, _turns: Sequence[Turn]) -> Reply:
        observed.append(transactions.holds_connection())
        return Reply("Done thinking.",
                     proposal={"kind": "delegate", "capabilities": ["example_invoice:read"]})

    setup_assistant.install(assistant)
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["chasing"]["id"]
    answer = _say(c, alice, seat, "it should read invoices").json()

    assert observed == [False]
    assert answer["proposal"] == {"kind": "delegate", "capabilities": ["example_invoice:read"]}


def test_the_classifier_reads_a_message_while_the_item_stays_unlocked(
    per_user_client: TestClient, inbox_org: dict[str, Any], postgres_url: str,
    _uninstall: None,
) -> None:
    item = _release(inbox_org)
    observed: list[tuple[bool, bool]] = []

    def classifier(_text: str) -> approval_classifier.Verdict:
        with psycopg.connect(postgres_url) as other, other.cursor() as cur:
            try:
                cur.execute("SELECT id FROM inbox_items WHERE id = %s FOR UPDATE NOWAIT",
                            (item,))
                lockable = True
            except psycopg.errors.LockNotAvailable:
                lockable = False
            other.rollback()
        observed.append((transactions.holds_connection(), lockable))
        return "approve"

    approval_classifier.install(classifier)
    c, alice = per_user_client, inbox_org["people"]["alice"]
    said = _say_in_item(c, alice, item, "ok, pay it", 1).json()

    assert observed == [(False, True)]
    assert (said["verdict"], said["state"]) == ("approve", "approved")
