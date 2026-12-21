"""What a person changed in a fill before saving the form, kept as a correction and
taught to the Screen Assistant — all but the form's never_teach fields
(CRADLE-DECISIONS.md #102). Real app, database and permission cache."""

# ruff: noqa: F811 — the fixtures imported below are the test arguments

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz import Principal
from agent.screens import fills, submit
from agent.screens.description import ScreenForm
from agent.seats import lessons
from agent.services.errors import Conflict, NotFound
from agent.transactions import transactional
from tests.routes.test_authz_routes import _sql
from tests.routes.test_lessons import _Hippo, hippo  # noqa: F401
from tests.routes.test_screen_assistant import (  # noqa: F401
    configured,
    form_declared,
    screen,
)

FILLED = {"labour_hours": {"value": 1.5, "source": "the labour list"},
          "notes": {"value": "front brakes", "source": "your message"},
          "price": {"value": 120, "source": "the stock list"}}


def _person(url: str, email: str) -> Principal:
    uid = _sql(url, "SELECT id::text AS id FROM users WHERE email = %s", email)[0]["id"]
    return Principal(id=str(uid), kind="human")


def _fill(url: str, seat: str, email: str) -> str:
    form = ScreenForm.model_validate({"id": "example_estimate", "fields": [
        {"name": name} for name in FILLED]})
    told = fills.fill(fills.FillScope(seat, _person(url, email).id, form), FILLED, [])
    return str(told["fill_id"])


@transactional
def _save(person: Principal, fill_id: str, submitted: dict[str, Any]) -> dict[str, Any]:
    """The project's save: its own write, then the one call, in one transaction."""
    return submit.record_submit(person, fill_id, submitted)


def _corrections(url: str) -> list[dict[str, Any]]:
    return _sql(url, "SELECT fill_id::text AS fill_id, form_id, item_id, capability, changed, "
                     "untaught, teach, before, after FROM seat_corrections")


def test_a_changed_field_is_taught_and_a_changed_amount_only_kept(
    screen: dict[str, Any], form_declared: None, postgres_url: str,
) -> None:
    alice = _person(postgres_url, "alice@example.com")
    fill_id = _fill(postgres_url, screen["seat"], "alice@example.com")
    told = _save(alice, fill_id, {"labour_hours": "2", "notes": "front brakes",
                                  "price": "180"})
    assert told == {"fill_id": fill_id, "changed": ["labour_hours", "price"]}

    [kept] = _corrections(postgres_url)
    assert (kept["fill_id"], kept["form_id"], kept["item_id"], kept["capability"]) == (
        fill_id, "example_estimate", None, None)
    assert (kept["changed"], kept["untaught"], kept["teach"]) == (
        ["labour_hours", "price"], ["price"], True)
    assert kept["after"] == {"labour_hours": "2", "notes": "front brakes", "price": "180"}

    said = lessons.describe_form_lessons(screen["seat"], "example_estimate", "Estimate")
    assert said.startswith("- When you fill Estimate: labour_hours: you filled 1.5, "
                           "alice@example.com changed it to 2")
    assert "price" not in said and "180" not in said


def test_an_unchanged_save_records_nothing_but_the_save(
    screen: dict[str, Any], form_declared: None, postgres_url: str,
) -> None:
    alice = _person(postgres_url, "alice@example.com")
    fill_id = _fill(postgres_url, screen["seat"], "alice@example.com")
    assert _save(alice, fill_id, {"labour_hours": "1.50", "price": 120})["changed"] == []
    assert _corrections(postgres_url) == []
    saved = _sql(postgres_url, "SELECT submitted_at FROM screen_fills WHERE id = %s", fill_id)
    assert saved[0]["submitted_at"] is not None


def test_only_the_person_who_asked_reports_it_and_once(
    screen: dict[str, Any], form_declared: None, postgres_url: str,
) -> None:
    alice = _person(postgres_url, "alice@example.com")
    fiona = _person(postgres_url, "fiona@example.com")
    fill_id = _fill(postgres_url, screen["seat"], "alice@example.com")
    with pytest.raises(NotFound):
        _save(fiona, fill_id, {"labour_hours": "2"})
    _save(alice, fill_id, {"labour_hours": "2"})
    with pytest.raises(Conflict):
        _save(alice, fill_id, {"labour_hours": "3"})
    assert len(_corrections(postgres_url)) == 1


def test_an_undone_fill_teaches_nothing(
    per_user_client: TestClient, screen: dict[str, Any], form_declared: None,
    postgres_url: str,
) -> None:
    alice = _person(postgres_url, "alice@example.com")
    fill_id = _fill(postgres_url, screen["seat"], "alice@example.com")
    _sql(postgres_url, "UPDATE screen_fills SET undone_at = now() WHERE id = %s", fill_id)
    told = _save(alice, fill_id, {"labour_hours": "2"})
    assert (told["changed"], told["note"]) == ([], "the fill was undone")
    assert _corrections(postgres_url) == []


def test_only_amounts_changed_is_kept_and_never_taught(
    screen: dict[str, Any], form_declared: None, postgres_url: str,
    hippo: type[_Hippo],
) -> None:
    alice = _person(postgres_url, "alice@example.com")
    _save(alice, _fill(postgres_url, screen["seat"], "alice@example.com"), {"price": 99})
    [kept] = _corrections(postgres_url)
    assert (kept["untaught"], kept["teach"]) == (["price"], False)
    assert lessons.teach_corrections(hippo) == 0
    assert lessons.describe_form_lessons(screen["seat"], "example_estimate",
                                         "Estimate") == lessons.NOTHING


def test_the_lesson_reaches_memory_and_is_withdrawn_like_any_other(
    per_user_client: TestClient, screen: dict[str, Any], form_declared: None,
    postgres_url: str, hippo: type[_Hippo],
) -> None:
    c, fiona, seat = per_user_client, screen["people"]["fiona"], screen["seat"]
    alice = _person(postgres_url, "alice@example.com")
    _save(alice, _fill(postgres_url, seat, "alice@example.com"),
          {"labour_hours": "2", "price": "180"})
    assert lessons.teach_corrections(hippo) == 1
    [(_, concept)] = hippo.ingested
    assert concept["tags"] == ["correction", "form example_estimate"]
    assert [f["attribute"] for f in concept["facts"]] == ["changed labour_hours",
                                                          "corrected by"]

    [kept] = c.get(f"/api/org/agents/{seat}/corrections", headers=fiona).json()["items"]
    assert (kept["item_id"], kept["form_id"], kept["untaught"]) == (
        None, "example_estimate", ["price"])
    withdrawn = c.post(f"/api/org/agents/{seat}/corrections/{kept['id']}/withdraw",
                       headers=fiona)
    assert withdrawn.status_code == 200, withdrawn.text
    assert lessons.teach_corrections(hippo) == 1
    assert hippo.ingested[-1][1]["facts"][0]["attribute"] == "withdrawn"
    assert lessons.describe_form_lessons(seat, "example_estimate", "Estimate") == lessons.NOTHING
