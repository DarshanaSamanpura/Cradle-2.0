"""'Every capability' stays every capability — live patterns on a group
(CRADLE-DECISIONS.md #68; the pilot's F29).

An administrator appointed with ``authz-grant --capabilities "*"`` holds what the
catalog holds now and whatever it holds later: a capability added after the grant
(a Cradle upgrade, a project's new one, a rename) needs no re-grant, and can be
granted on to others straight away.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent.authz import registry
from scripts import authz_grant, register_functions
from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _register, _sql

Headers = dict[str, str]


@pytest.fixture
def parcel_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The shipped registry plus example_parcel:track, so authz-grant's registry
    sync keeps it live — a capability that exists at grant time."""
    track = registry.CapabilityRecord(key="example_parcel:track", kind="service", module="m",
                                      function="f", risk_class="write")
    path = tmp_path / "registry.json"
    path.write_text(register_functions.render(
        sorted([*registry.load()[0], track], key=lambda c: c.key)), encoding="utf-8")
    monkeypatch.setattr(registry, "REGISTRY_PATH", path)


def _admin(c: TestClient, url: str, *patterns: str) -> tuple[str, Headers]:
    """An administrator holding ``patterns``; returns their group and headers."""
    _, auth = _register(c, "admin@example.com")
    with psycopg.connect(url, row_factory=dict_row) as conn:
        granted = authz_grant.grant(conn, "admin@example.com", patterns=list(patterns))
    assert wait_until(lambda: c.get("/api/admin/groups", headers=auth).status_code == 200)
    return granted.group_id, auth


def _arrives(url: str, key: str, *, retired: bool = False) -> None:
    """A capability appears in the catalog — as an upgrade's registry sync would add it."""
    _sql(url, "INSERT INTO system_functions (id, key, module, function, risk_class, retired_at) "
              "VALUES (gen_random_uuid(), %s, 'm', 'f', 'write', "
              "CASE WHEN %s THEN now() END)", key, retired)


def _holds(c: TestClient, auth: Headers) -> set[str]:
    return set(c.get("/api/me/entitlements", headers=auth).json()["capabilities"])


def test_a_capability_added_later_is_held_and_can_be_granted_on(
        per_user_client: TestClient, postgres_url: str) -> None:
    c = per_user_client
    _, auth = _admin(c, postgres_url, "*")
    _arrives(postgres_url, "example_parcel:track")
    assert wait_until(lambda: "example_parcel:track" in _holds(c, auth))  # no re-grant

    group = c.post("/api/admin/groups", json={"name": "dispatch"}, headers=auth).json()["id"]
    granted = c.put(f"/api/admin/groups/{group}/capabilities/example_parcel:track", headers=auth)
    assert granted.status_code == 204, granted.text  # the pilot's 403 "beyond your reach"


@pytest.mark.usefixtures("parcel_registry")
def test_a_resource_pattern_holds_that_resource_only(per_user_client: TestClient,
                                                     postgres_url: str) -> None:
    c = per_user_client
    _, auth = _admin(c, postgres_url, "example_parcel:*")
    _arrives(postgres_url, "example_parcel:open")
    _arrives(postgres_url, "example_parcel_box:open")  # a longer resource name, not a match
    _arrives(postgres_url, "example_parcel:old", retired=True)
    assert wait_until(lambda: "example_parcel:open" in _holds(c, auth))
    held = _holds(c, auth)
    assert {"example_parcel:track", "example_parcel:open"} <= held
    assert not {"example_parcel_box:open", "example_parcel:old"} & held


def test_the_group_shows_its_patterns_and_gives_them_up_there(
        per_user_client: TestClient, postgres_url: str) -> None:
    c = per_user_client
    gid, auth = _admin(c, postgres_url, "*")
    _arrives(postgres_url, "example_parcel:track")
    assert wait_until(lambda: "example_parcel:track" in _holds(c, auth))

    detail = c.get(f"/api/admin/groups/{gid}", headers=auth).json()
    assert detail["patterns"] == ["*"]
    by_key: dict[str, Any] = {e["key"]: e for e in detail["capabilities"]}
    assert by_key["example_parcel:track"]["pattern"] == "*"
    assert by_key["authz_group:read"]["pattern"] is None  # granted explicitly as well
    listed = {g["id"]: g for g in c.get("/api/admin/groups", headers=auth).json()["items"]}
    assert listed[gid]["patterns"] == ["*"]

    one = c.delete(f"/api/admin/groups/{gid}/capabilities/example_parcel:track", headers=auth)
    assert one.status_code == 403 and "'*'" in one.json()["detail"]
    assert c.delete(f"/api/admin/groups/{gid}/capabilities/*", headers=auth).status_code == 204
    assert wait_until(lambda: "example_parcel:track" not in _holds(c, auth))
    assert "authz_group:read" in _holds(c, auth)  # explicit grants stay
    again = c.delete(f"/api/admin/groups/{gid}/capabilities/*", headers=auth)
    assert again.status_code == 404


def test_a_pattern_is_never_granted_through_the_admin_api(per_user_client: TestClient,
                                                          postgres_url: str) -> None:
    c = per_user_client
    _, auth = _admin(c, postgres_url, "*")
    group = c.post("/api/admin/groups", json={"name": "dispatch"}, headers=auth).json()["id"]
    for pattern in ("*", "example_parcel:*"):
        refused = c.put(f"/api/admin/groups/{group}/capabilities/{pattern}", headers=auth)
        assert refused.status_code == 403 and "make authz-grant" in refused.json()["detail"]


@pytest.mark.usefixtures("parcel_registry")
def test_the_grant_keeps_the_pattern_not_a_snapshot(per_user_client: TestClient,
                                                    postgres_url: str) -> None:
    gid, _ = _admin(per_user_client, postgres_url, "*", "example_parcel:track")
    assert _sql(postgres_url, "SELECT pattern FROM group_capability_patterns "
                              "WHERE group_id = %s", gid) == [{"pattern": "*"}]
    explicit = _sql(postgres_url, "SELECT f.key FROM group_functions gf JOIN system_functions f "
                                  "ON f.id = gf.function_id WHERE gf.group_id = %s "
                                  "AND f.key = 'example_parcel:track'", gid)
    assert explicit == []  # covered by '*', so not copied in as well
