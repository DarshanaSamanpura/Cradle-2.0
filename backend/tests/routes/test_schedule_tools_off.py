"""``AGENT_SCHEDULING=false`` — agents no longer inherit managing their own
schedules; a manager can still delegate it to one (CRADLE-DECISIONS.md #56)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agent.authz import NotPermitted
from agent.authz.decisions import AGENT_SCHEDULING
from agent.services import org_schedules
from agent.settings import Settings
from tests.routes.test_schedule_tools import NAMES, _agent
from tests.routes.test_schedules import SCHEDULE_CAPABILITIES


@pytest.fixture
def per_user_settings(per_user_settings: Settings) -> Settings:
    return per_user_settings.model_copy(update={"agent_scheduling": False})


@pytest.fixture
def scheduling_reset() -> Iterator[None]:
    yield
    from agent.authz.decisions import set_agent_scheduling

    set_agent_scheduling(True)


def test_switched_off_no_agent_inherits_it(inbox_org: dict[str, Any],
                                           scheduling_reset: None) -> None:
    agent = _agent(inbox_org)
    assert not AGENT_SCHEDULING & agent.permissions.capabilities  # type: ignore[union-attr]
    assert not NAMES & {t.name for t in inbox_org["adapter"].tools(agent)}
    with pytest.raises(NotPermitted):
        org_schedules.list_schedules(agent, inbox_org["chasing"]["id"])["items"]


def test_switched_off_a_manager_can_still_delegate_it_to_one_agent(
        per_user_client: TestClient, inbox_org: dict[str, Any], scheduling_reset: None) -> None:
    from tests.events.conftest import wait_until

    c, admin, alice = per_user_client, inbox_org["admin"], inbox_org["people"]["alice"]
    for key in SCHEDULE_CAPABILITIES:
        assert c.put(f"/api/admin/groups/{inbox_org['groups']['ap']}/capabilities/{key}",
                     headers=admin).status_code == 204
    seat = inbox_org["chasing"]["id"]
    assert wait_until(lambda: c.put(f"/api/org/agents/{seat}/delegations/org_schedule:create",
                                    headers=alice).status_code == 204)
    assert wait_until(lambda: "schedule_my_work" in {
        t.name for t in inbox_org["adapter"].tools(_agent(inbox_org))})
    assert "list_my_schedules" not in {t.name for t in inbox_org["adapter"].tools(
        _agent(inbox_org))}
