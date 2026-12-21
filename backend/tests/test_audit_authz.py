"""Tests for scripts/audit_authz.py — hardening Task 9, the authorization gates.

Every gate is shown failing on a deliberately broken fixture and passing on a
correct one, and doing nothing when there is no services/ to check.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from scripts import audit_authz, register_functions

SERVICE = "backend/agent/services/billing/commands.py"


def _src(code: str) -> str:
    return textwrap.dedent(code).lstrip()


GOOD_SERVICE = _src('''
    from agent.authz import Principal, requires
    from agent.transactions import connection, transactional

    @requires("example_invoice:void", risk="write", entity="invoice_id")
    @transactional
    def void_invoice(principal: Principal, invoice_id: str) -> None:
        """Void one invoice."""
        with connection().cursor() as cur:
            cur.execute("UPDATE invoices SET void = true WHERE id = %s", (invoice_id,))

    def _helper() -> int:
        return 1
''')


# ── 9a — adapters reach data only through services ──────────────────


def _with_service(**files: str) -> dict[str, str]:
    return {SERVICE: GOOD_SERVICE, **files}


@pytest.mark.parametrize("import_line", [
    "import psycopg",
    "from psycopg.rows import dict_row",
    "from agent import db",
    "from agent.db import DbConn",
    "from agent.transactions import connection",
    "from agent import transactions",
])
def test_9a_a_route_touching_the_database_fails(import_line: str) -> None:
    failures = audit_authz.check_adapter_isolation(
        _with_service(**{"backend/agent/routes/billing_routes.py": import_line + "\n"}))
    assert len(failures) == 1 and "Task 9a" in failures[0] and "billing_routes.py" in failures[0]


def test_9a_a_route_taking_a_connection_dependency_fails() -> None:
    route = "def f(conn=Depends(get_db_conn)): ...\n"
    assert audit_authz.check_adapter_isolation(
        _with_service(**{"backend/agent/routes/x.py": route})) != []


def test_9a_toolkits_and_tools_py_are_adapters_too() -> None:
    files = _with_service(**{"backend/agent/toolkits/pdf.py": "import psycopg\n",
                             "backend/agent/tools.py": "from agent import db\n"})
    assert len(audit_authz.check_adapter_isolation(files)) == 2


def test_9a_a_route_calling_a_service_passes() -> None:
    route = "from agent.services import billing\n\ndef f(p): return billing.void_invoice(p, 'x')\n"
    assert audit_authz.check_adapter_isolation(
        _with_service(**{"backend/agent/routes/billing_routes.py": route})) == []


def test_9a_framework_internals_are_not_adapters() -> None:
    files = _with_service(**{"backend/agent/authz/decisions.py": "from agent.db import DbConn\n",
                             "backend/agent/server.py": "from agent import db\n"})
    assert audit_authz.check_adapter_isolation(files) == []


def test_9a_the_exemption_list_is_honoured_and_replaces_the_default() -> None:
    files = _with_service(**{"backend/agent/routes/auth_routes.py": "from agent import db\n",
                             "backend/agent/routes/legacy.py": "import psycopg\n"})
    assert len(audit_authz.check_adapter_isolation(files)) == 1  # default exempts auth_routes
    pyproject = '[tool.cradle.authz]\nadapter_db_access = ["agent/routes/legacy.py"]\n'
    [failure] = audit_authz.check_adapter_isolation(files, pyproject)
    assert "auth_routes.py" in failure


def test_9a_windows_paths_are_understood() -> None:
    files = _with_service(**{"backend\\agent\\routes\\x.py": "import psycopg\n"})
    assert audit_authz.check_adapter_isolation(files) != []


# ── 9b — every public service function is a capability ──────────────


def test_9b_an_undecorated_public_service_function_fails() -> None:
    code = GOOD_SERVICE + "\ndef export_all(principal) -> list:\n    return []\n"
    [failure] = audit_authz.check_service_entry_points({SERVICE: code})
    assert "export_all" in failure and "without @requires" in failure


def test_9b_the_principal_must_come_first() -> None:
    code = _src('''
        @requires("example_invoice:read", risk="read")
        def read(invoice_id, principal): ...
    ''')
    [failure] = audit_authz.check_service_entry_points({SERVICE: code})
    assert "first positional parameter" in failure


def test_9b_private_functions_and_private_modules_are_helpers() -> None:
    files = {SERVICE: GOOD_SERVICE,
             "backend/agent/services/billing/_math.py": "def total(xs): return sum(xs)\n"}
    assert audit_authz.check_service_entry_points(files) == []


def test_9b_async_capabilities_count() -> None:
    code = _src('''
        @requires("example_invoice:get", risk="read")
        async def get(principal, invoice_id): ...
    ''')
    assert audit_authz.check_service_entry_points({SERVICE: code}) == []


# ── 9c — the registry matches the code ──────────────────────────────


def _project(tmp_path: Path, code: str | None) -> tuple[Path, Path]:
    agent = tmp_path / "agent"
    (agent / "authz").mkdir(parents=True)
    if code is not None:
        (agent / "services" / "billing").mkdir(parents=True)
        (agent / "services" / "billing" / "commands.py").write_text(code, encoding="utf-8")
    return agent, agent / "authz" / "registry.json"


def test_9c_a_current_registry_passes(tmp_path: Path) -> None:
    agent, registry = _project(tmp_path, GOOD_SERVICE)
    registry.write_text(register_functions.render(register_functions.collect(agent)),
                        encoding="utf-8")
    assert audit_authz.check_registry_in_sync(agent, registry) == []


def test_9c_an_unregistered_capability_fails(tmp_path: Path) -> None:
    agent, registry = _project(tmp_path, GOOD_SERVICE)
    registry.write_text(register_functions.render([]), encoding="utf-8")
    [failure] = audit_authz.check_registry_in_sync(agent, registry)
    assert "declared but unregistered: example_invoice:void" in failure


def test_9c_a_capability_gone_from_the_code_fails(tmp_path: Path) -> None:
    agent, registry = _project(tmp_path, GOOD_SERVICE)
    registry.write_text(register_functions.render(register_functions.collect(agent)),
                        encoding="utf-8")
    (agent / "services" / "billing" / "commands.py").write_text("", encoding="utf-8")
    [failure] = audit_authz.check_registry_in_sync(agent, registry)
    assert "registered but gone from code: example_invoice:void" in failure


def test_9c_a_changed_risk_class_fails(tmp_path: Path) -> None:
    agent, registry = _project(tmp_path, GOOD_SERVICE)
    registry.write_text(register_functions.render(register_functions.collect(agent)),
                        encoding="utf-8")
    source = agent / "services" / "billing" / "commands.py"
    source.write_text(GOOD_SERVICE.replace('risk="write"', 'risk="irreversible"'),
                      encoding="utf-8")
    [failure] = audit_authz.check_registry_in_sync(agent, registry)
    assert "entries differ" in failure


def test_9c_a_duplicate_key_is_reported_not_raised(tmp_path: Path) -> None:
    agent, registry = _project(tmp_path, GOOD_SERVICE + GOOD_SERVICE.replace(
        "def void_invoice", "def void_again"))
    [failure] = audit_authz.check_registry_in_sync(agent, registry)
    assert "declared twice" in failure


def test_9c_a_stale_registry_is_caught_even_with_no_services_left(tmp_path: Path) -> None:
    agent, registry = _project(tmp_path, None)
    registry.write_text('{"capabilities": [{"key": "example_invoice:void"}]}', encoding="utf-8")
    assert audit_authz.check_registry_in_sync(agent, registry) != []


# ── 9d — risk floor ─────────────────────────────────────────────────


@pytest.mark.parametrize(("body", "floor"), [
    ('cur.execute("INSERT INTO invoices VALUES (%s)", (1,))', "write"),
    ('cur.execute("UPDATE invoices SET x = 1")', "write"),
    ('cur.execute("DELETE FROM invoices")', "write"),
    ('cur.execute("TRUNCATE invoices")', "irreversible"),
    ('httpx.post("https://example.com")', "external"),
])
def test_9d_a_read_label_on_a_writing_body_fails(body: str, floor: str) -> None:
    code = _src(f'''
        import httpx

        @requires("example_invoice:peek", risk="read")
        def peek(principal):
            {body}
    ''')
    [failure] = audit_authz.check_risk_floor({SERVICE: code})
    assert "declares risk='read'" in failure and repr(floor) in failure


def test_9d_evidence_is_followed_into_module_local_helpers() -> None:
    code = _src('''
        def _persist(cur):
            cur.execute("DELETE FROM invoices WHERE id = 1")

        @requires("example_invoice:peek", risk="read")
        def peek(principal):
            _persist(None)
    ''')
    assert audit_authz.check_risk_floor({SERVICE: code}) != []


def test_9d_raising_a_class_and_leaving_it_unclassified_both_pass() -> None:
    code = _src('''
        @requires("example_invoice:peek", risk="irreversible")
        def peek(principal):
            cur.execute("SELECT 1")

        @requires("example_invoice:purge")
        def purge(principal):
            cur.execute("TRUNCATE invoices")
    ''')
    assert audit_authz.check_risk_floor({SERVICE: code}) == []


def test_9d_a_docstring_mentioning_deletion_is_not_evidence() -> None:
    code = _src('''
        @requires("example_invoice:list", risk="read")
        def list_all(principal):
            """Lists invoices. DELETE FROM the UI is a separate capability."""
            return []
    ''')
    assert audit_authz.check_risk_floor({SERVICE: code}) == []


# ── 9e — no HTTP in services ────────────────────────────────────────


@pytest.mark.parametrize("line", [
    "from fastapi import HTTPException",
    "from starlette.exceptions import HTTPException",
    "import fastapi",
    "raise HTTPException(status_code=404)",
])
def test_9e_http_in_a_service_fails(line: str) -> None:
    [failure] = audit_authz.check_no_http_in_services({SERVICE: GOOD_SERVICE + line + "\n"})
    assert "Task 9e" in failure


def test_9e_domain_exceptions_pass() -> None:
    code = GOOD_SERVICE + "from agent.services.errors import NotFound\n"
    assert audit_authz.check_no_http_in_services({SERVICE: code}) == []


# ── The template and the empty case ─────────────────────────────────


def test_every_gate_is_a_no_op_without_services() -> None:
    adapters_only = {"backend/agent/routes/x.py": "import psycopg\n"}
    assert audit_authz.run(adapters_only) == []


def test_the_shipped_code_passes_every_gate() -> None:
    backend = Path(__file__).resolve().parent.parent
    files = {str(p.relative_to(backend.parent)): p.read_text(encoding="utf-8")
             for p in (backend / "agent").rglob("*.py")}
    pyproject = (backend / "pyproject.toml").read_text(encoding="utf-8")
    assert audit_authz.run(files, pyproject) == []
    assert audit_authz.check_registry_in_sync(
        backend / "agent", backend / "agent" / "authz" / "registry.json") == []


def test_config_parsing_tolerates_garbage() -> None:
    assert audit_authz.parse_authz_config("not toml [") == {}
    assert audit_authz.parse_authz_config("") == {}
