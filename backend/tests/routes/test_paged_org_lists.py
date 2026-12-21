"""The organization's lists and the inbox page the same way (CRADLE-DECISIONS.md #78)."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tests.routes.test_inbox import _call
from tests.routes.test_paged_admin_lists import _walk
from tests.routes.test_schedules import inbox_org  # noqa: F401 — with schedule capabilities


def test_the_inbox_pages_most_urgent_first_with_a_total(
    per_user_client: TestClient, inbox_org: dict[str, Any],  # noqa: F811
) -> None:
    c, alice = per_user_client, inbox_org["people"]["alice"]
    for n in range(5):
        asked = _call(inbox_org["adapter"], inbox_org["payments"], "ask_owner",
                      title=f"Question {n}", question="Which PO?")
        assert asked.ok, asked
    first = c.get("/api/inbox", params={"limit": 2}, headers=alice).json()
    assert (len(first["items"]), first["total"]) == (2, 5)
    pages = _walk(c, "/api/inbox", alice, limit=2)
    deadlines = [i["deadline"] for page in pages for i in page]
    assert [len(p) for p in pages] == [2, 2, 1] and deadlines == sorted(deadlines)


def test_agent_seats_templates_and_schedules_page(
    per_user_client: TestClient, inbox_org: dict[str, Any], postgres_url: str,  # noqa: F811
) -> None:
    c, alice, admin = per_user_client, inbox_org["people"]["alice"], inbox_org["admin"]
    seats = _walk(c, "/api/org/agents", alice, limit=1)
    assert [[s["title"] for s in p] for p in seats] == [["AP Chasing"], ["AP Payment Preparation"]]

    templates = _walk(c, "/api/org/templates", admin, limit=4)
    names = [t["name"] for page in templates for t in page]
    assert len(templates) > 1 and names == sorted(names)

    seat = inbox_org["chasing"]["id"]
    for hour in (9, 8, 10):
        made = c.post(f"/api/org/agents/{seat}/schedules", headers=alice,
                      json={"instruction": f"at {hour}", "at": f"2099-01-01T{hour:02d}:00"})
        assert made.status_code == 201, made.text
    schedules = _walk(c, f"/api/org/agents/{seat}/schedules", alice, limit=2)
    assert [[s["instruction"] for s in p] for p in schedules] == [["at 8", "at 9"], ["at 10"]]
