"""The Screen Assistant (CRADLE-DECISIONS.md #99): one per company beneath its System
Administrator, opened by Cradle, read only and never woken, behind the Assistant
panel every person holding ``org_screen_assistant:ask`` may use.

Real app, database and permission cache; the chat handler is the day-zero
EchoHandler, which names the seat it was handed. The panel asks over AG-UI,
``POST /api/agui/screen`` (CRADLE-DECISIONS.md #112)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.screens import fills
from agent.screens.description import ScreenForm
from agent.seats import screen_assistant
from agent.services.screen import NO_ACCESS
from tests.events.conftest import wait_until
from tests.fixtures.forms import EXAMPLE_FORM, declare
from tests.fixtures.services import ap
from tests.routes.test_agent_seat_routes import _adapter
from tests.routes.test_authz_routes import _sql

Headers = dict[str, str]
ASK = "org_screen_assistant:ask"


def _assistants(url: str) -> list[dict[str, Any]]:
    return _sql(url, "SELECT id::text AS id, reports_to::text AS reports_to, layer, "
                     "template_ref, title FROM positions "
                     "WHERE seat_kind = 'screen_assistant' AND retired_at IS NULL")


def _run(screen: dict[str, Any]) -> dict[str, Any]:
    """An AG-UI run asking about ``screen``."""
    return {"threadId": "t-panel", "runId": "r-panel",
            "messages": [{"id": "m1", "role": "user", "content": "How do I add a part?"}],
            "tools": [], "forwardedProps": {},
            "context": [{"description": "cradle.screen", "value": json.dumps(screen)}]}


def _ask(c: TestClient, auth: Headers, screen: dict[str, Any] | None = None) -> Any:
    return c.post("/api/agui/screen", json=_run(screen or {"page": "/estimates/12"}),
                  headers=auth)


@pytest.fixture
def configured() -> Iterator[None]:
    yield
    screen_assistant.configure(screen_assistant.Config())


@pytest.fixture
def screen(per_user_client: TestClient, org: dict[str, Any], postgres_url: str,
           configured: None) -> dict[str, Any]:
    """Fiona's Finance Manager is the System Administrator; Alice and Fiona may ask."""
    c, admin = per_user_client, org["admin"]
    marked = c.put(f"/api/org/positions/{org['seats']['root']}/system-administrator",
                   headers=admin)
    assert marked.status_code == 200, marked.text
    for group in ("root", "ap"):
        granted = c.put(f"/api/admin/groups/{org['groups'][group]}/capabilities/{ASK}",
                        headers=admin)
        assert granted.status_code == 204, granted.text
    c.put(f"/api/admin/groups/{org['groups']['root']}/capabilities/org_schedule:create",
          headers=admin)
    [seat] = _assistants(postgres_url)
    agent = _sql(postgres_url, "SELECT holder_id::text AS id FROM position_holders "
                               "WHERE position_id = %s AND until IS NULL", seat["id"])[0]["id"]
    return {"seat": seat["id"], "agent": agent, **org}


# ── Opened by Cradle, beneath the System Administrator ──────────────


def test_marking_a_system_administrator_opens_one_beneath_it(
    per_user_client: TestClient, screen: dict[str, Any], postgres_url: str,
) -> None:
    c, root, ap = per_user_client, screen["seats"]["root"], screen["seats"]["ap"]
    [seat] = _assistants(postgres_url)
    assert (seat["reports_to"], seat["layer"], seat["template_ref"], seat["title"]) == (
        root, "system", "cradle:screen_assistant", "Screen Assistant")
    budget = _sql(postgres_url, "SELECT metric, period, cap FROM seat_budgets "
                                "WHERE seat_id = %s", seat["id"])
    assert [(b["metric"], b["period"], float(b["cap"])) for b in budget] == [
        ("calls", "day", 2000.0)]

    moved = c.put(f"/api/org/positions/{ap}/system-administrator", headers=screen["admin"])
    assert moved.status_code == 200, moved.text
    assert [s["reports_to"] for s in _assistants(postgres_url)] == [ap]  # it moves with it


def test_the_startup_check_marks_an_old_company_and_opens_one_once(
    per_user_client: TestClient, admin: Headers, postgres_url: str, configured: None,
) -> None:
    c = per_user_client
    screen_assistant.configure(screen_assistant.Config(enabled=False))
    assert c.post("/api/org/templates/hotel/import", json={},
                  headers=admin).status_code == 201
    assert _assistants(postgres_url) == []
    _sql(postgres_url, "UPDATE positions SET system_administrator = false")  # before #98

    screen_assistant.configure(screen_assistant.Config(calls_per_day=300))
    assert screen_assistant.ensure_screen_assistants() == 1
    assert screen_assistant.ensure_screen_assistants() == 0
    marked = _sql(postgres_url, "SELECT id::text AS id, template_ref FROM positions "
                                "WHERE system_administrator")
    assert [m["template_ref"] for m in marked] == ["hotel@2:system_administrator"]
    assert [s["reports_to"] for s in _assistants(postgres_url)] == [marked[0]["id"]]
    cap = _sql(postgres_url, "SELECT cap FROM seat_budgets b JOIN positions p ON p.id = "
                             "b.seat_id WHERE p.seat_kind = 'screen_assistant'")
    assert float(cap[0]["cap"]) == 300


def test_an_import_opens_one_and_off_opens_none(
    per_user_client: TestClient, admin: Headers, postgres_url: str, configured: None,
) -> None:
    c = per_user_client
    assert c.post("/api/org/templates/hotel/import", json={},
                  headers=admin).status_code == 201
    assert len(_assistants(postgres_url)) == 1
    screen_assistant.configure(screen_assistant.Config(enabled=False))
    assert screen_assistant.ensure_screen_assistants() == 0


# ── Read only, never woken ──────────────────────────────────────────


def test_it_holds_its_forms_reads_and_nothing_delegated(
    per_user_client: TestClient, screen: dict[str, Any], postgres_url: str,
    form_declared: None,
) -> None:
    c, fiona, seat = per_user_client, screen["people"]["fiona"], screen["seat"]
    for key in ("example_invoice:match", "example_invoice:read"):
        refused = c.put(f"/api/org/agents/{seat}/delegations/{key}", headers=fiona)
        assert refused.status_code == 403
        assert "the Screen Assistant only reads" in refused.json()["detail"]
    # a delegation that got in some other way gives it nothing either (#104)
    _sql(postgres_url, "INSERT INTO delegations (seat_id, function_id, granted_by) "
                       "SELECT %s, f.id, %s FROM system_functions f "
                       "WHERE f.key = 'org_agent:retire'", seat, screen["seats"]["root"])
    adapter = _adapter(c)
    held = adapter.principal(screen["agent"]).permissions
    assert held is not None and held.on_behalf_only
    assert wait_until(lambda: adapter.principal(screen["agent"]).permissions.capabilities  # type: ignore[union-attr]
                      == frozenset({"example_invoice:read", "example_purchase_order:read"}))


@pytest.mark.parametrize(("method", "path", "body"), [
    ("post", "subscriptions", {"event_key": "example_invoice.ingest.succeeded"}),
    ("post", "schedules", {"instruction": "Check the forms", "rrule": "FREQ=DAILY;BYHOUR=8"}),
    ("delete", "", None),
])
def test_it_is_never_woken_or_retired(
    per_user_client: TestClient, screen: dict[str, Any], method: str, path: str,
    body: dict[str, Any] | None,
) -> None:
    c, fiona = per_user_client, screen["people"]["fiona"]
    url = f"/api/org/agents/{screen['seat']}" + (f"/{path}" if path else "")
    response = (c.post(url, json=body, headers=fiona) if method == "post"
                else c.delete(url, headers=fiona))
    assert response.status_code == 403, response.text
    assert "the Screen Assistant only reads" in response.json()["detail"]


# ── The Assistant panel ─────────────────────────────────────────────


def test_a_person_with_the_capability_asks_their_companys_one(
    per_user_client: TestClient, screen: dict[str, Any],
) -> None:
    c = per_user_client
    assert wait_until(lambda: _ask(c, screen["people"]["alice"]).status_code != 403)
    response = _ask(c, screen["people"]["alice"])
    assert response.status_code == 200, response.text
    assert "Screen Assistant] You said" in response.text

    assert _ask(c, screen["people"]["bob"]).status_code == 403  # Payroll was not granted it
    to_a_seat = c.post(f"/api/agui/seat/{screen['seat']}", json=_run({"page": "/x"}),
                       headers=screen["people"]["alice"])
    assert to_a_seat.status_code == 422  # the screen goes to the Screen Assistant


def test_the_panel_says_when_there_is_none_or_it_is_off(
    per_user_client: TestClient, org: dict[str, Any], configured: None,
) -> None:
    c, admin, alice = per_user_client, org["admin"], org["people"]["alice"]
    refused = _ask(c, alice)  # no access yet: said in the panel's words (#105)
    assert (refused.status_code, refused.json()["detail"]) == (403, NO_ACCESS)
    c.put(f"/api/admin/groups/{org['groups']['ap']}/capabilities/{ASK}", headers=admin)
    assert wait_until(lambda: _ask(c, alice).status_code != 403)
    none = _ask(c, alice)
    assert none.status_code == 409
    assert none.json()["code"] == "screen_assistant_not_set_up"
    screen_assistant.configure(screen_assistant.Config(enabled=False))
    off = _ask(c, alice)
    assert (off.status_code, off.json()["code"]) == (409, "screen_assistant_off")


def test_its_activity_shows_who_asked_how_much(
    per_user_client: TestClient, screen: dict[str, Any], postgres_url: str,
) -> None:
    c, fiona, seat = per_user_client, screen["people"]["fiona"], screen["seat"]
    alice = _sql(postgres_url, "SELECT id::text AS id FROM users "
                               "WHERE email = 'alice@example.com'")[0]["id"]
    for tokens in (100, 250):
        _sql(postgres_url, "INSERT INTO seat_runs (id, seat_id, trigger, requested_by, tokens_in, "
                           "tokens_out, outcome, finished_at) "
                           "VALUES (gen_random_uuid(), %s, 'chat', %s, %s, 10, 'done', now())", seat, alice, tokens)
    activity = c.get(f"/api/org/agents/{seat}/activity", headers=fiona).json()
    assert activity["by_person"] == [{"person": alice, "email": "alice@example.com",
                                      "runs": 2, "tokens_in": 350, "tokens_out": 20}]


# ── Fills (CRADLE-DECISIONS.md #100) ────────────────────────────────


def _user(url: str, email: str) -> str:
    return str(_sql(url, "SELECT id::text AS id FROM users WHERE email = %s", email)[0]["id"])


def _filled(url: str, seat: str, email: str) -> str:
    form = ScreenForm.model_validate({"id": "example_estimate",
                                      "fields": [{"name": "labour_hours"}]})
    turn = fills.FillScope(seat, _user(url, email), form)
    told = fills.fill(turn, {"labour_hours": {"value": 1.5, "source": "the labour list"}}, [])
    [event] = turn.outbox
    assert event.body["fill_id"] == told["fill_id"]
    return str(told["fill_id"])


def test_a_malformed_screen_description_is_refused_before_the_stream(
    per_user_client: TestClient, screen: dict[str, Any],
) -> None:
    c, alice = per_user_client, screen["people"]["alice"]
    assert _ask(c, alice, {"page": "/x", "surprise": 1}).status_code == 422


def test_a_fill_is_recorded_for_the_company_and_the_person(
    per_user_client: TestClient, screen: dict[str, Any], postgres_url: str,
) -> None:
    fill_id = _filled(postgres_url, screen["seat"], "alice@example.com")
    [row] = _sql(postgres_url, "SELECT f.form_id, f.fields, f.requested_by::text AS person, "
                               "f.tenant_id IS NOT DISTINCT FROM p.tenant_id AS same_company "
                               "FROM screen_fills f JOIN positions p ON p.id = f.seat_id "
                               "WHERE f.id = %s", fill_id)
    assert (row["form_id"], row["person"], row["same_company"]) == (
        "example_estimate", _user(postgres_url, "alice@example.com"), True)
    assert row["fields"] == {"labour_hours": {"value": 1.5, "source": "the labour list"}}


def test_only_the_person_who_asked_undoes_a_fill_and_twice_is_once(
    per_user_client: TestClient, screen: dict[str, Any], postgres_url: str,
) -> None:
    c, alice, fiona = per_user_client, screen["people"]["alice"], screen["people"]["fiona"]
    fill_id = _filled(postgres_url, screen["seat"], "alice@example.com")
    url = f"/api/screen/fills/{fill_id}/undo"
    assert wait_until(lambda: c.post(url, headers=fiona).status_code != 403)
    assert c.post(url, headers=fiona).status_code == 404  # not hers: not shown to exist
    first = c.post(url, headers=alice)
    assert first.status_code == 200, first.text
    again = c.post(url, headers=alice)
    assert again.json()["undone_at"] == first.json()["undone_at"]
    assert c.post("/api/screen/fills/not-an-id/undo", headers=alice).status_code == 404


def test_undo_comes_with_asking(
    per_user_client: TestClient, screen: dict[str, Any], postgres_url: str,
) -> None:
    c, bob = per_user_client, screen["people"]["bob"]  # Payroll may not ask
    fill_id = _filled(postgres_url, screen["seat"], "alice@example.com")
    refused = c.post(f"/api/screen/fills/{fill_id}/undo", headers=bob)
    assert refused.status_code == 403
    assert refused.json()["detail"] == NO_ACCESS


def test_a_saved_fill_cannot_be_undone(
    per_user_client: TestClient, screen: dict[str, Any], postgres_url: str,
) -> None:
    c, alice = per_user_client, screen["people"]["alice"]
    fill_id = _filled(postgres_url, screen["seat"], "alice@example.com")
    _sql(postgres_url, "UPDATE screen_fills SET submitted_at = now() WHERE id = %s", fill_id)
    url = f"/api/screen/fills/{fill_id}/undo"
    assert wait_until(lambda: c.post(url, headers=alice).status_code != 403)
    saved = c.post(url, headers=alice)
    assert (saved.status_code, saved.json()["code"]) == (409, "fill_submitted")



# ── Forms declare their tools (CRADLE-DECISIONS.md #101) ────────────


@pytest.fixture
def form_declared(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("agent.tools.TOOLS", ap.TOOLS)  # the fixture's tools, as the project's
    declare(monkeypatch, EXAMPLE_FORM)


class _Heard:
    """A chat handler that keeps the target each message was sent to."""

    name = "heard"

    def __init__(self) -> None:
        self.targets: list[Any] = []

    async def respond(self, text: str, user_id: str | None, target: Any = None,
                      chat_run: Any = None) -> AsyncIterator[str]:
        self.targets.append(target)
        yield "ok"


def test_only_a_person_who_may_open_the_form_has_it_filled(
    per_user_client: TestClient, screen: dict[str, Any], form_declared: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c, alice, fiona = per_user_client, screen["people"]["alice"], screen["people"]["fiona"]
    heard = _Heard()
    monkeypatch.setattr(c.app.state, "handler", heard)  # type: ignore[attr-defined]
    for person in (alice, fiona):
        def may_ask(p: Headers = person) -> bool:
            return bool(_ask(c, p).status_code != 403)

        assert wait_until(may_ask)

    def on(form_id: str) -> dict[str, Any]:
        return {"page": "/estimates/12", "form": {"id": form_id,
                                                  "fields": [{"name": "labour_hours"}]}}

    heard.targets.clear()
    for person, form_id in ((alice, "example_estimate"), (fiona, "example_estimate"),
                            (alice, "example_not_declared")):
        assert _ask(c, person, screen=on(form_id)).status_code == 200
    # Alice may match invoices, which opens it; Fiona's screen naming it is not enough.
    assert [t.form_id for t in heard.targets] == ["example_estimate", None, None]
