"""A project's routes and toolkits are found by folder (CRADLE-DECISIONS.md #67;
the pilot's F24).

Each test puts throwaway modules on ``agent.routes`` / ``agent.toolkits``' search
path from a temporary folder, so nothing is written into the repo. They hold for
any project, not only the empty template (the pilot's F28): every throwaway name
carries the reserved ``example_`` prefix (#64), and each test compares only what
it added against what the project already had.
"""

from __future__ import annotations

import sys
import textwrap
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient

import agent.routes
import agent.toolkits
from agent import discovery, tools
from agent.server import create_app
from agent.settings import Settings

_THROWAWAY = ("agent.routes.example_", "agent.toolkits.example_")


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A folder searched as part of agent/routes/ and agent/toolkits/."""
    routes, toolkits = tmp_path / "routes", tmp_path / "toolkits"
    routes.mkdir()
    toolkits.mkdir()
    monkeypatch.setattr(agent.routes, "__path__", [*agent.routes.__path__, str(routes)])
    monkeypatch.setattr(agent.toolkits, "__path__", [*agent.toolkits.__path__, str(toolkits)])
    tools_before = list(tools.TOOLS)
    yield tmp_path
    for name in [n for n in sys.modules if n.startswith(_THROWAWAY)]:
        del sys.modules[name]  # only ours: a project's real modules stay loaded
    tools.TOOLS[:] = tools_before


def _write(folder: Path, name: str, source: str) -> None:
    assert name.startswith("example_")
    (folder / f"{name}.py").write_text(textwrap.dedent(source), encoding="utf-8")


def _routers() -> list[str]:
    return [name for name, _ in discovery.project_routers()]


ROUTE = """
    from fastapi import APIRouter
    router = APIRouter()

    @router.get("{path}")
    def handler() -> dict[str, str]:
        return {{"from": "{name}"}}
"""


def test_a_project_route_module_is_included(project: Path, single_settings: Settings) -> None:
    before = _routers()
    _write(project / "routes", "example_routes", ROUTE.format(path="/api/example/ping", name="x"))
    (project / "routes" / "_example_helpers.py").write_text(
        textwrap.dedent(ROUTE.format(path="/api/example/private", name="private")),
        encoding="utf-8")
    _write(project / "routes", "example_shapes", "VALUE = 1\n")  # no router: a helper module
    with TestClient(create_app(single_settings)) as c:
        assert c.get("/api/example/ping").json() == {"from": "x"}
        assert c.get("/api/example/private").status_code == 404  # "_" modules are private
        assert c.get("/api/health").status_code == 200   # Cradle's still there
    assert [n for n in _routers() if n not in before] == ["agent.routes.example_routes"]


def test_a_route_clashing_with_cradles_stops_startup(project: Path,
                                                     single_settings: Settings) -> None:
    _write(project / "routes", "example_clash", ROUTE.format(path="/api/health", name="mine"))
    with pytest.raises(RuntimeError, match=r"GET /api/health .* agent.routes.example_clash"):
        create_app(single_settings)


def test_a_router_found_twice_stops_startup(project: Path, single_settings: Settings) -> None:
    _write(project / "routes", "example_routes", ROUTE.format(path="/api/example/ping", name="x"))
    _write(project / "routes", "example_gathering", """
        from fastapi import APIRouter
        from agent.routes import example_routes
        router = APIRouter()
        router.include_router(example_routes.router)
    """)
    with pytest.raises(RuntimeError, match="two handlers for the same route"):
        create_app(single_settings)


def test_a_broken_module_stops_startup(project: Path, single_settings: Settings) -> None:
    _write(project / "routes", "example_broken", "import no_such_module_anywhere\n")
    with pytest.raises(ModuleNotFoundError):
        create_app(single_settings)


def test_a_project_toolkit_registers_its_tools(project: Path) -> None:
    before = discovery.import_project_toolkits()
    _write(project / "toolkits", "example_parts", """
        from agent.tools import CustomTool, register_tool

        def example_order_part(principal, part: str) -> dict[str, str]:
            return {"ordered": part}

        register_tool(CustomTool("example_order_part", "Order a part", example_order_part))
    """)
    found = discovery.import_project_toolkits()
    assert [n for n in found if n not in before] == ["agent.toolkits.example_parts"]
    assert "example_order_part" in tools.tool_names()


def test_cradles_own_modules_are_never_rediscovered() -> None:
    cradle_routes = {f"agent.routes.{m}" for m in discovery.CRADLE_ROUTE_MODULES}
    cradle_toolkits = {f"agent.toolkits.{m}" for m in discovery.CRADLE_TOOLKIT_MODULES}
    assert not cradle_routes & set(_routers())  # a project's own may be listed; never Cradle's
    assert not cradle_toolkits & set(discovery.import_project_toolkits())


def test_parameter_names_do_not_make_a_different_route() -> None:
    first, second = APIRouter(), APIRouter()
    first.add_api_route("/api/x/{id}", lambda: None, methods=["GET"])
    second.add_api_route("/api/x/{seat_id}", lambda: None, methods=["GET"])
    second.add_api_route("/api/x/{seat_id}", lambda: None, methods=["PUT"])  # another method
    with pytest.raises(RuntimeError, match="GET /api/x"):
        discovery.check_unique_routes([*first.routes, *second.routes])
    discovery.check_unique_routes([*first.routes, second.routes[1]])  # GET and PUT: fine
