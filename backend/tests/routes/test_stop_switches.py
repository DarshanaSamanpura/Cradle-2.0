"""Stop switches — one agent seat, or every agent in a tenant (CRADLE-DECISIONS.md
#92). AP Payment Preparation and AP Chasing work under Alice; Bob manages
neither. For the tenant switch, Payment Preparation is moved into a tenant of its
own and Chasing stays outside it."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from hippodb_agent.core.llm import LlmResponse

from agent.authz import Principal
from agent.authz.permissions import Permissions
from agent.chat import ChatTarget
from agent.runtime import session as session_mod
from agent.runtime.chat_handler import SdkChatHandler
from agent.runtime.metering import MeteredLlm
from agent.seats import control, routing
from agent.seats.runtime import SeatRuntime, SeatWork, Wake, install_handler
from agent.services.agent_seats import resume_tenant_agents, stop_tenant_agents
from agent.settings import Settings
from agent.toolkits.adapter import AgentAdapter
from tests.routes.test_authz_routes import _sql
from tests.routes.test_seat_runs import _runs
from tests.runtime.fakes import FakeHippo, ScriptedLlm

TENANT_KEYS = frozenset({"org_tenant:stop_agents", "org_tenant:resume_agents"})


class _Model:
    def chat(self, *_args: Any, **_kwargs: Any) -> LlmResponse:
        return LlmResponse(text="ok", stop_reason="end_turn")


def _works(work: SeatWork) -> None:
    MeteredLlm(_Model()).chat("system", [], [])
    assert work.call("prepare_payment_run", total=10).ok


@pytest.fixture
def runtime(inbox_org: dict[str, Any]) -> Iterator[SeatRuntime]:
    install_handler(_works)
    yield SeatRuntime(inbox_org["adapter"], cast(Any, None), workers=0)
    install_handler(None)


def _wake(org: dict[str, Any], seat: str = "payments", n: int = 1) -> Wake:
    s = org[seat]
    return Wake(s["id"], s["agent_id"], "example_invoice.ingested", f"example_invoice:{n}", str(n))


def _stop(c: TestClient, org: dict[str, Any], who: str = "alice", reason: str = "Wrong prices",
          ) -> Any:
    return c.post(f"/api/org/agents/{org['payments']['id']}/stop", json={"reason": reason},
                  headers=org["people"][who])


def _resume(c: TestClient, org: dict[str, Any]) -> Any:
    return c.post(f"/api/org/agents/{org['payments']['id']}/resume",
                  headers=org["people"]["alice"])


def _call(org: dict[str, Any]) -> Any:
    adapter: AgentAdapter = org["adapter"]
    return adapter.call(adapter.principal(org["payments"]["agent_id"]), "prepare_payment_run",
                        {"total": 10})


def test_a_stopped_seat_is_not_woken_not_run_and_cannot_call(
    per_user_client: TestClient, inbox_org: dict[str, Any], runtime: SeatRuntime,
    postgres_url: str,
) -> None:
    c, alice, seat = per_user_client, inbox_org["people"]["alice"], inbox_org["payments"]
    _sql(postgres_url, "INSERT INTO seat_subscriptions (seat_id, event_key, declared_by) "
         "SELECT %s, 'example_invoice.match.succeeded', id FROM users "
         "WHERE email = 'alice@example.com' RETURNING 1", seat["id"])
    assert seat["id"] in {s.seat_id for s in routing.load()}
    assert _stop(c, inbox_org).status_code == 200

    assert seat["id"] not in {s.seat_id for s in routing.load()}  # no event routed to it
    runtime.process(_wake(inbox_org))  # a wake already queued
    [run] = _runs(c, alice, seat["id"])
    assert (run["outcome"], run["refused_why"], run["llm_rounds"]) == ("refused", "stopped", 0)
    refused = _call(inbox_org)
    assert (refused.ok, refused.error) == (False, "stopped")
    assert refused.detail.startswith("I have been stopped by alice@example.com: Wrong prices.")

    detail = c.get(f"/api/org/agents/{seat['id']}", headers=alice).json()
    assert detail["stopped"] is True
    assert (detail["stop"]["scope"], detail["stop"]["reason"]) == ("seat", "Wrong prices")
    listed = c.get("/api/org/agents", headers=alice).json()["items"]
    assert {s["title"]: s["stopped"] for s in listed} == {
        "AP Payment Preparation": True, "AP Chasing": False}

    assert _resume(c, inbox_org).status_code == 200
    assert seat["id"] in {s.seat_id for s in routing.load()}
    runtime.process(_wake(inbox_org, n=2))
    assert _runs(c, alice, seat["id"])[0]["outcome"] == "done"


def test_a_run_going_on_stops_at_its_next_step(
    inbox_org: dict[str, Any], runtime: SeatRuntime, postgres_url: str,
) -> None:
    seen: dict[str, Any] = {}

    def stopped_midway(work: SeatWork) -> None:
        model = MeteredLlm(_Model())
        model.chat("system", [], [])
        _sql(postgres_url, "UPDATE positions SET stopped_at = now(), stop_reason = 'Halt' "
             "WHERE id = %s RETURNING 1", work.wake.seat_id)
        seen["call"] = work.call("prepare_payment_run", total=10)
        with pytest.raises(control.AgentStopped):
            model.chat("system", [], [])

    install_handler(stopped_midway)
    runtime.process(_wake(inbox_org))
    assert (seen["call"].ok, seen["call"].error) == (False, "stopped")


def test_a_stopped_seats_chat_answers_without_a_model_call(
    per_user_client: TestClient, inbox_org: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hippodb_agent.memory.client as client_mod

    async def no_seed(_settings: Settings, _fabric: str) -> None:
        return None

    llm = ScriptedLlm("Hello.")
    monkeypatch.setattr(client_mod, "HippoClient", FakeHippo)
    monkeypatch.setattr(session_mod, "build_llm", lambda _s, _m="": llm)
    monkeypatch.setattr(session_mod, "_seed_once", no_seed)
    seat = inbox_org["payments"]
    target = ChatTarget(seat["id"], seat["agent_id"], "AP Payment Preparation", "Prepare runs.",
                        "acme_seat_payments", inbox_org["adapter"])
    assert _stop(per_user_client, inbox_org).status_code == 200

    async def talk() -> str:
        return "".join([x async for x in SdkChatHandler(Settings()).respond("hi", "a", target)
                        if isinstance(x, str)])

    assert asyncio.run(talk()).startswith("I have been stopped by alice@example.com")
    assert llm.seen_systems == []


def test_the_tenant_switch_is_its_own_flag(
    per_user_client: TestClient, inbox_org: dict[str, Any], runtime: SeatRuntime,
    postgres_url: str,
) -> None:
    c, seat = per_user_client, inbox_org["payments"]
    assert _stop(c, inbox_org, reason="Checking a price").status_code == 200  # by hand
    tenant = uuid.uuid4()
    _sql(postgres_url, "INSERT INTO tenants (id, name) VALUES (%s, 'Practice 7') RETURNING id",
         tenant)
    _sql(postgres_url, "UPDATE positions SET tenant_id = %s WHERE id = %s RETURNING 1",
         tenant, seat["id"])
    alice_id = _sql(postgres_url, "SELECT id FROM users WHERE email = 'alice@example.com'")[0]["id"]
    admin = Principal(id=str(alice_id), kind="human", tenant_id=str(tenant),
                      permissions=Permissions(capabilities=TENANT_KEYS))

    stop_tenant_agents(admin, "Learner away")
    assert _stopped(seat["id"]).scope == "seat"  # its own stop is said first
    assert control.stopped(inbox_org["chasing"]["id"]) is None  # outside the tenant

    resume_tenant_agents(admin)  # the away monitor resumes the company...
    assert _stopped(seat["id"]).reason == "Checking a price"  # ...the hand stop holds
    _sql(postgres_url, "UPDATE positions SET stopped_at = NULL WHERE id = %s RETURNING 1",
         seat["id"])  # resumed by hand (Alice is outside the tenant, so not through her)
    assert control.stopped(seat["id"]) is None

    stop_tenant_agents(admin, "Learner away")
    stop = _stopped(seat["id"])
    assert (stop.scope, stop.reason) == ("tenant", "Learner away")
    assert control.says(stop).startswith("Every agent in this organization has been stopped")
    runtime.process(_wake(inbox_org))
    assert [r["refused_why"] for r in _sql(postgres_url, "SELECT refused_why FROM seat_runs "
                                           "WHERE seat_id = %s", seat["id"])] == ["stopped"]
    resume_tenant_agents(admin)
    assert control.stopped(seat["id"]) is None


def _stopped(seat_id: str) -> control.Stop:
    stop = control.stopped(seat_id)
    assert stop is not None
    return stop


def test_who_may_stop_and_what_a_stop_needs(
    per_user_client: TestClient, inbox_org: dict[str, Any],
) -> None:
    c, people = per_user_client, inbox_org["people"]
    assert _stop(c, inbox_org, who="bob").status_code == 403
    assert _stop(c, inbox_org, reason="").status_code == 422
    assert _stop(c, inbox_org, reason="   ").status_code == 422
    tenantless = c.post("/api/org/tenant/agents/stop", json={"reason": "x"},
                        headers=people["alice"])
    assert tenantless.status_code == 422 and "no tenant" in tenantless.json()["detail"]
