"""Corrections taught (CRADLE-DECISIONS.md #97). Alice corrects AP Chasing's supplier
emails; the lessons reach Chasing's briefing at once and its HippoDb fabric through
the teach_corrections job."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.seats import lessons
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_authz_routes import _sql
from tests.routes.test_org_chart_routes import _until

Headers = dict[str, str]


def _corrected(c: TestClient, org: dict[str, Any], text: str, *, teach: bool = True,
               note: str | None = None) -> None:
    adapter: AgentAdapter = org["adapter"]
    sent = adapter.call(adapter.principal(org["chasing"]["agent_id"]), "send_supplier_message",
                        {"supplier": "acme", "text": "Where is the PO?"})
    assert sent.item_id is not None
    decided = c.post(f"/api/inbox/{sent.item_id}/decision",
                     json={"decision": "correct", "version": 1, "teach": teach, "note": note,
                           "arguments": {"supplier": "acme", "text": text}},
                     headers=org["people"]["alice"])
    assert decided.json()["state"] == "approved", decided.text


def _lessons(c: TestClient, org: dict[str, Any]) -> str:
    seat = org["chasing"]["id"]
    body = c.get(f"/api/org/agents/{seat}/briefing", headers=org["people"]["alice"]).json()
    return body["lessons"]  # type: ignore[no-any-return]


@pytest.fixture
def org(inbox_org: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    from tests.fixtures.services import ap

    monkeypatch.setattr("agent.tools.TOOLS", ap.TOOLS)  # the fixture's tools, as the project's
    return inbox_org


class _Hippo:
    """Records what is ingested into which fabric; ``failing`` raises instead."""

    ingested: list[tuple[str, dict[str, Any]]] = []
    failing = False

    def __init__(self, fabric: str) -> None:
        self.fabric = fabric

    async def ingest(self, concepts: list[dict[str, Any]]) -> Any:
        if _Hippo.failing:
            raise ConnectionError("HippoDb is down")
        _Hippo.ingested.extend((self.fabric, c) for c in concepts)
        return {}

    async def close(self) -> None:
        return None


@pytest.fixture
def hippo() -> Iterator[type[_Hippo]]:
    _Hippo.ingested, _Hippo.failing = [], False
    yield _Hippo


# ── The briefing ────────────────────────────────────────────────────


def test_a_correction_is_in_the_briefing_as_soon_as_it_is_kept(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    assert _lessons(per_user_client, org) == lessons.NOTHING
    _corrected(per_user_client, org, "Where is PO 12? Reply by Friday.", note="Give a date")
    text = _lessons(per_user_client, org)
    assert text.startswith(
        "- When you use send_supplier_message: text: you wrote Where is the PO?, "
        "alice@example.com changed it to Where is PO 12? Reply by Friday. — \"Give a date\"")
    assert text.endswith("Do what these say next time, unless the case is different.")


def test_the_briefing_lists_the_five_newest(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    for n in range(lessons.MAX_LESSONS + 1):
        _corrected(per_user_client, org, f"Version {n}")
    text = _lessons(per_user_client, org)
    assert text.count("- When you use") == lessons.MAX_LESSONS
    assert "Version 0" not in text and f"Version {lessons.MAX_LESSONS}" in text


def test_withdrawn_unticked_or_no_longer_held_is_not_taught(
    per_user_client: TestClient, org: dict[str, Any],
) -> None:
    c, alice, seat = per_user_client, org["people"]["alice"], org["chasing"]["id"]
    _corrected(c, org, "One-off wording", teach=False)
    assert _lessons(c, org) == lessons.NOTHING

    _corrected(c, org, "Wrong lesson")
    [kept, _] = c.get(f"/api/org/agents/{seat}/corrections", headers=alice).json()["items"]
    c.post(f"/api/org/agents/{seat}/corrections/{kept['id']}/withdraw", headers=alice)
    assert _lessons(c, org) == lessons.NOTHING  # gone from the next turn

    _corrected(c, org, "A good lesson")
    assert "A good lesson" in _lessons(c, org)
    revoked = c.delete(f"/api/org/agents/{seat}/delegations/example_supplier_message:send",
                       headers=alice)
    assert revoked.status_code in (200, 204)
    adapter: AgentAdapter = org["adapter"]
    _until(lambda: "example_supplier_message:send" not in adapter.principal(
        org["chasing"]["agent_id"]).permissions.capabilities)  # type: ignore[union-attr]
    assert _lessons(c, org) == lessons.NOTHING  # it no longer does that work


# ── The seat's memory ───────────────────────────────────────────────


def test_the_job_teaches_each_lesson_once_into_the_seats_fabric(
    per_user_client: TestClient, org: dict[str, Any], hippo: type[_Hippo], postgres_url: str,
) -> None:
    _corrected(per_user_client, org, "Where is PO 12?", note="Name the PO")
    _corrected(per_user_client, org, "One-off", teach=False)
    assert lessons.teach_corrections(hippo) == 1
    assert lessons.teach_corrections(hippo) == 0

    [(fabric, concept)] = hippo.ingested
    assert fabric == org["chasing"]["fabric_name"]
    assert concept["tags"] == ["correction", "example_supplier_message:send"]
    assert {"attribute": "why", "value": "Name the PO"} in concept["facts"]
    assert {"attribute": "changed text",
            "value": "from Where is the PO? to Where is PO 12?"} in concept["facts"]
    taught = _sql(postgres_url, "SELECT count(*) AS n FROM seat_corrections "
                                "WHERE taught_at IS NOT NULL")
    assert taught[0]["n"] == 1


def test_hippodb_down_leaves_the_lesson_for_the_next_tick(
    per_user_client: TestClient, org: dict[str, Any], hippo: type[_Hippo],
) -> None:
    _corrected(per_user_client, org, "Where is PO 12?")
    hippo.failing = True
    assert lessons.teach_corrections(hippo) == 0
    hippo.failing = False
    assert lessons.teach_corrections(hippo) == 1


def test_withdrawing_a_taught_lesson_marks_it_in_the_fabric(
    per_user_client: TestClient, org: dict[str, Any], hippo: type[_Hippo],
) -> None:
    c, alice, seat = per_user_client, org["people"]["alice"], org["chasing"]["id"]
    _corrected(c, org, "Where is PO 12?")
    assert lessons.teach_corrections(hippo) == 1
    [kept] = c.get(f"/api/org/agents/{seat}/corrections", headers=alice).json()["items"]
    assert kept["taught_at"] is not None
    c.post(f"/api/org/agents/{seat}/corrections/{kept['id']}/withdraw", headers=alice)

    assert lessons.teach_corrections(hippo) == 1
    assert lessons.teach_corrections(hippo) == 0
    first, second = (concept for _, concept in hippo.ingested)
    assert second["label"] == first["label"]
    assert second["facts"][0]["attribute"] == "withdrawn"
