"""``make org-import`` — the project's starting chart, imported once, groups bound.

Real app, database, permission cache, event bus and capabilities: the script's
core runs as the administrator ``make authz-grant`` appointed, against the
shipped accounting-firm template standing in for a project's own.
"""

from __future__ import annotations

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from agent.authz import Principal
from scripts import org_import
from scripts.org_import import OrgImportError, administrator, import_chart
from tests.routes.test_authz_routes import _make_admin, _register, _sql

TEMPLATE = "accounting_firm"


def _admin(c: TestClient, url: str, email: str = "admin@example.com") -> Principal:
    _register(c, email)
    _make_admin(url, email)
    with psycopg.connect(url, row_factory=dict_row) as conn:
        return administrator(conn, c.app.state.principals, email)  # type: ignore[attr-defined]


def _group(c: TestClient, auth: dict[str, str], name: str) -> str:
    response = c.post("/api/admin/groups", json={"name": name}, headers=auth)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _members(url: str, group: str) -> set[str]:
    return {r["title"] for r in _sql(
        url, "SELECT p.title FROM principal_groups pg JOIN positions p ON p.id = pg.principal_id "
             "WHERE pg.group_id = %s", group)}


def test_the_starting_chart_is_imported_once_and_its_positions_join_their_groups(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    c = per_user_client
    admin = _admin(c, postgres_url)
    _, auth = _register(c, "admin2@example.com")
    _make_admin(postgres_url, "admin2@example.com")
    partners = _group(c, auth, "partners")

    first = import_chart(admin, TEMPLATE)

    assert first.imported and first.positions == 14
    assert _members(postgres_url, partners) >= {"Managing Partner", "Client Services Partner"}
    assert "bookkeeping" in first.missing_groups  # not created yet: reported, not invented
    refs = _sql(postgres_url, "SELECT count(*) AS n FROM positions WHERE template_ref LIKE %s",
                f"{TEMPLATE}%")
    assert refs[0]["n"] == 14

    bookkeeping = _group(c, auth, "bookkeeping")
    again = import_chart(admin, TEMPLATE)

    assert not again.imported and again.positions == 14  # no second copy
    assert _sql(postgres_url, "SELECT count(*) AS n FROM positions WHERE template_ref LIKE %s",
                f"{TEMPLATE}%")[0]["n"] == 14
    assert _members(postgres_url, bookkeeping)  # bound on the re-run
    assert "bookkeeping" not in again.missing_groups


def test_the_import_is_audited_as_the_administrator(
    per_user_client: TestClient, postgres_url: str,
) -> None:
    admin = _admin(per_user_client, postgres_url)
    import_chart(admin, TEMPLATE)

    def audited() -> bool:
        return bool(_sql(postgres_url, "SELECT 1 FROM audit_log WHERE capability = "
                                       "'org_template:import' AND actor_id = %s", admin.id))

    from tests.events.conftest import wait_until

    assert wait_until(audited, timeout=10)


def test_an_unknown_template_or_person_is_reported(per_user_client: TestClient,
                                                   postgres_url: str) -> None:
    admin = _admin(per_user_client, postgres_url)
    with pytest.raises(OrgImportError, match="no org template"):
        import_chart(admin, "no_such_template")
    with psycopg.connect(postgres_url, row_factory=dict_row) as conn, \
            pytest.raises(OrgImportError, match="no user registered"):
        administrator(conn, per_user_client.app.state.principals,  # type: ignore[attr-defined]
                      "nobody@example.com")


def test_someone_without_the_capabilities_is_refused(per_user_client: TestClient,
                                                     postgres_url: str) -> None:
    c = per_user_client
    _register(c, "plain@example.com")
    with psycopg.connect(postgres_url, row_factory=dict_row) as conn:
        plain = administrator(conn, c.app.state.principals, "plain@example.com")  # type: ignore[attr-defined]
    from agent.authz import NotPermitted

    with pytest.raises(NotPermitted):
        import_chart(plain, TEMPLATE)


def test_main_refuses_outside_per_user_mode(capsys: pytest.CaptureFixture[str]) -> None:
    from agent.settings import Settings

    assert org_import.main(["--email", "a@b.c", "--template", TEMPLATE],
                           Settings(fabric_strategy="single")) == 2
    assert "not per-user" in capsys.readouterr().err


def test_main_runs_end_to_end_and_reports(
    per_user_client: TestClient, per_user_settings: Any, postgres_url: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _register(per_user_client, "admin@example.com")
    _make_admin(postgres_url, "admin@example.com")
    code = org_import.main(["--email", "admin@example.com", "--template", TEMPLATE],
                           per_user_settings)
    out = capsys.readouterr()
    assert code == 0, out.err
    assert "accounting_firm" in out.out and "imported" in out.out
    assert "do not exist yet" in out.err
