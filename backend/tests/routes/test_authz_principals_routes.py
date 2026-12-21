"""The principal directory — who an administrator can administer — end to end."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from agent.paging import DEFAULT_LIMIT
from tests.events.conftest import wait_until
from tests.routes.test_authz_routes import _eventually, _make_admin, _register, _sql


def _admin(client: TestClient, url: str, email: str = "admin@example.com") -> tuple[str, dict]:
    uid, auth = _register(client, email)
    _make_admin(url, email)
    assert _eventually(client, "/api/admin/principals", auth, 200)
    return uid, auth


def _emails(client: TestClient, auth: dict, q: str | None = None) -> list[str | None]:
    params = {} if q is None else {"q": q}
    rows = client.get("/api/admin/principals", headers=auth, params=params).json()["items"]
    return [r["email"] for r in rows]


def test_an_administrator_lists_principals_with_emails_and_groups(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    uid, auth = _admin(per_user_client, postgres_url)
    other, _ = _register(per_user_client, "bob@example.com")

    rows = per_user_client.get("/api/admin/principals", headers=auth).json()["items"]
    assert rows == [
        {"id": uid, "kind": "human", "email": "admin@example.com", "title": None, "owner_id": None,
         "groups": ["authz-admins"]},
        {"id": other, "kind": "human", "email": "bob@example.com", "title": None, "owner_id": None,
         "groups": []},
    ]


def test_the_email_filter_is_a_case_insensitive_prefix(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    _, auth = _admin(per_user_client, postgres_url)
    for email in ("alice@example.com", "alan@example.com", "bob.al@example.com"):
        _register(per_user_client, email)

    assert _emails(per_user_client, auth, "AL") == ["alan@example.com", "alice@example.com"]
    assert _emails(per_user_client, auth, "   ") == _emails(per_user_client, auth)


def test_like_wildcards_in_the_filter_are_literal(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    _, auth = _admin(per_user_client, postgres_url)
    _register(per_user_client, "a_b@example.com")
    _register(per_user_client, "axb@example.com")

    assert _emails(per_user_client, auth, "a_") == ["a_b@example.com"]
    assert _emails(per_user_client, auth, "%") == []


def test_everyone_can_be_browsed_a_page_at_a_time(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    _, auth = _admin(per_user_client, postgres_url)
    for _ in range(DEFAULT_LIMIT + 10):
        _sql(postgres_url, "INSERT INTO principals (id, kind) VALUES (%s, 'human')", uuid.uuid4())
    first = per_user_client.get("/api/admin/principals", headers=auth).json()
    assert (len(first["items"]), first["total"]) == (DEFAULT_LIMIT, DEFAULT_LIMIT + 11)
    assert first["items"][0]["email"] == "admin@example.com"  # people with an email first
    before = {str(r["id"]) for r in _sql(postgres_url, "SELECT id FROM principals")}
    _sql(postgres_url, "INSERT INTO principals (id, kind) VALUES (%s, 'human')", uuid.uuid4())
    second = per_user_client.get("/api/admin/principals", headers=auth,
                                 params={"cursor": first["next_cursor"]}).json()
    ids = [r["id"] for r in first["items"] + second["items"]]
    # Nothing twice, nothing that was there missed; a row added meanwhile shows only
    # if it sorts after the cursor.
    assert len(ids) == len(set(ids)) and before <= set(ids) and second["next_cursor"] is None
    refused = per_user_client.get("/api/admin/principals", headers=auth,
                                  params={"cursor": "garbage"})
    assert refused.status_code == 422
    assert per_user_client.get("/api/admin/principals", headers=auth,
                               params={"limit": 201}).status_code == 422


def test_an_agent_is_listed_with_its_owners_email(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    uid, auth = _admin(per_user_client, postgres_url)
    agent = uuid.uuid4()
    _sql(postgres_url, "INSERT INTO principals (id, kind, owner_id) VALUES (%s, 'agent', %s)",
         agent, uuid.UUID(uid))

    rows = per_user_client.get("/api/admin/principals", headers=auth).json()["items"]
    [listed] = [r for r in rows if r["kind"] == "agent"]
    assert listed == {"id": str(agent), "kind": "agent", "email": "admin@example.com",
                      "title": None, "owner_id": uid, "groups": []}


def test_principal_detail_shows_groups_and_principal_restrictions(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    uid, auth = _admin(per_user_client, postgres_url)
    restriction = uuid.uuid4()
    _sql(postgres_url,
         "INSERT INTO data_restrictions (id, scope, target_id, resource, denied_columns) "
         "VALUES (%s, 'principal', %s, 'example_employee', '[\"salary\"]')",
         restriction, uuid.UUID(uid))

    detail = per_user_client.get(f"/api/admin/principals/{uid}", headers=auth).json()
    [group] = detail["groups"]
    assert group["name"] == "authz-admins"
    assert detail["email"] == "admin@example.com"
    assert detail["restrictions"] == [{"id": str(restriction), "resource": "example_employee",
                                       "denied_columns": ["salary"], "row_predicate": None}]


def test_an_unknown_or_malformed_principal_is_404(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    _, auth = _admin(per_user_client, postgres_url)
    for pid in (str(uuid.uuid4()), "not-a-uuid"):
        assert per_user_client.get(f"/api/admin/principals/{pid}", headers=auth).status_code == 404


def test_another_tenants_principals_are_neither_listed_nor_found(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    uid, auth = _admin(per_user_client, postgres_url)
    theirs, _ = _register(per_user_client, "theirs@example.com")
    tenant, elsewhere = uuid.uuid4(), uuid.uuid4()
    _sql(postgres_url, "UPDATE principals SET tenant_id = %s WHERE id = %s", tenant, uuid.UUID(uid))
    _sql(postgres_url, "UPDATE groups SET tenant_id = %s", tenant)
    _sql(postgres_url, "UPDATE principals SET tenant_id = %s WHERE id = %s",
         elsewhere, uuid.UUID(theirs))

    assert wait_until(lambda: _emails(per_user_client, auth) == ["admin@example.com"])
    assert per_user_client.get(f"/api/admin/principals/{theirs}", headers=auth).status_code == 404
