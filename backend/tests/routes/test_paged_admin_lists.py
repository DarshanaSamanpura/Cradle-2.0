"""Every administration list pages the same way (CRADLE-DECISIONS.md #78):
``{items, next_cursor}``, followed to the end with no row twice and none missed."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tests.routes.test_authz_principals_routes import _admin
from tests.routes.test_tenancy import _invite, _tenant_admin

Headers = dict[str, str]


def _walk(client: TestClient, path: str, auth: Headers, **params: Any) -> list[list[Any]]:
    """Every page of ``path``, following ``next_cursor``."""
    pages: list[list[Any]] = []
    cursor = None
    while True:
        query = {**params, **({"cursor": cursor} if cursor else {})}
        body = client.get(path, headers=auth, params=query).json()
        pages.append(body["items"])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


def test_capabilities_and_events_page_and_search(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    _, auth = _admin(per_user_client, postgres_url)
    for path in ("/api/admin/capabilities", "/api/admin/events"):
        pages = _walk(per_user_client, path, auth, limit=20)
        keys = [row["key"] for page in pages for row in page]
        assert len(pages) > 1 and all(len(p) == 20 for p in pages[:-1])
        assert keys == sorted(keys) and len(keys) == len(set(keys))
        assert keys == [r["key"] for page in _walk(per_user_client, path, auth, limit=200)
                        for r in page]
        assert not any(k.startswith("_k") for row in pages[0] for k in row)

    found = per_user_client.get("/api/admin/capabilities", headers=auth,
                                params={"q": "ORG_SCHEDULE"}).json()["items"]
    assert found and all("org_schedule" in c["key"] for c in found)
    # "%" is a literal, not a wildcard: only rows really containing one come back,
    # never the whole catalog (a project's descriptions may say "up to 10%").
    literal = per_user_client.get("/api/admin/capabilities", headers=auth,
                                  params={"q": "%", "limit": 200}).json()["items"]
    assert all("%" in c["key"] + (c["description"] or "") for c in literal)


def test_tools_page_with_the_sdks_first(per_user_client: TestClient, postgres_url: str) -> None:
    _, auth = _admin(per_user_client, postgres_url)
    pages = _walk(per_user_client, "/api/admin/tools", auth, limit=3)
    sources = [t["source"] == "project" for page in pages for t in page]
    assert len(pages) > 1 and sources == sorted(sources)
    names = [t["name"] for page in pages for t in page]
    assert len(names) == len(set(names))


def test_groups_page_by_name(per_user_client: TestClient, postgres_url: str) -> None:
    _, auth = _admin(per_user_client, postgres_url)
    for name in ("zeta", "alpha", "mid"):
        assert per_user_client.post("/api/admin/groups", json={"name": name},
                                    headers=auth).status_code == 201
    pages = _walk(per_user_client, "/api/admin/groups", auth, limit=2)
    assert [[g["name"] for g in p] for p in pages] == [["alpha", "authz-admins"],
                                                       ["mid", "zeta"]]


def test_invitations_page_newest_first(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    admin = _tenant_admin(per_user_client, postgres_url, "boss@a.example", "Garage A")
    for who in ("one", "two", "three"):
        _invite(per_user_client, admin, f"{who}@a.example")
    pages = _walk(per_user_client, "/api/admin/invitations", admin, limit=2)
    assert [[i["email"] for i in p] for p in pages] == [["three@a.example", "two@a.example"],
                                                        ["one@a.example"]]
