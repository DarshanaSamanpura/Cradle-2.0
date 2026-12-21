"""Finding a project's routes and toolkits by folder — no wiring to edit.

DERIVED FROM CRADLE-DECISIONS.md #67 (the Phase B pilot's F24).

A project puts a route module in ``agent/routes/`` and a toolkit in
``agent/toolkits/``; startup finds them. ``agent/server.py`` and
``agent/tools.py`` stay Cradle's files, so an upgrade never meets a project's
edits there.

- **Routes:** every module in ``agent/routes/`` that is not one of Cradle's and
  has a module-level ``router`` (an ``APIRouter``) is included, in name order.
- **Toolkits:** every module in ``agent/toolkits/`` that is not one of Cradle's is
  imported, so its ``register_tool(...)`` calls run.
- **Fillable forms:** every module in ``agent/screens/`` that is not one of Cradle's is
  imported, so its ``register_form(...)`` calls run (CRADLE-DECISIONS.md #101).

Modules whose names start with ``_`` are private helpers and are skipped. A
module that fails to import stops startup — a broken file is never silently
left out. Two handlers for the same method and path stop it too
(``check_unique_routes``). Services are not discovered here: ``register_functions``
reads capabilities from ``services/`` and ``toolkits/`` by their source, and a
service is reached only through a route or a tool.
"""

from __future__ import annotations

import importlib
import pkgutil
import re
from collections.abc import Iterable
from types import ModuleType
from typing import Any

#: Cradle's own route modules: ``server.py`` includes them itself, per mode.
CRADLE_ROUTE_MODULES = frozenset({
    "agent_memory_routes", "agent_oversight_routes", "agent_seat_routes", "agui_routes",
    "auth_routes", "authz_admin_routes", "authz_routes", "buddy_routes", "chat_targets",
    "correlation", "dependencies", "errors", "health", "identity", "inbox_routes",
    "org_chart_routes", "process_routes", "schedule_routes", "screen_routes",
    "seat_routes",
})
#: Cradle's own toolkit modules: the agent adapter offers them itself.
CRADLE_TOOLKIT_MODULES = frozenset({"adapter", "schedules", "work"})
#: Cradle's own modules in ``agent/screens/``: the rest declare a project's forms.
CRADLE_SCREEN_MODULES = frozenset({"access", "description", "fills", "forms", "submit",
                                   "undo"})


def _project_modules(package: str, cradle: frozenset[str]) -> list[ModuleType]:
    """Import every non-Cradle, non-private module directly in ``package``."""
    pkg = importlib.import_module(package)
    names = sorted(m.name for m in pkgutil.iter_modules(pkg.__path__)
                   if not m.name.startswith("_") and m.name not in cradle)
    return [importlib.import_module(f"{package}.{name}") for name in names]


def project_routers() -> list[tuple[str, Any]]:
    """``(module name, router)`` for each project route module, in name order."""
    from fastapi import APIRouter

    found = []
    for module in _project_modules("agent.routes", CRADLE_ROUTE_MODULES):
        router = getattr(module, "router", None)
        if isinstance(router, APIRouter):
            found.append((module.__name__, router))
    return found


def import_project_toolkits() -> list[str]:
    """Import every project toolkit, so its tools register. Returns their names."""
    return [m.__name__ for m in _project_modules("agent.toolkits", CRADLE_TOOLKIT_MODULES)]


def import_project_forms() -> list[str]:
    """Import every project form module, so its forms register. Returns their names."""
    return [m.__name__ for m in _project_modules("agent.screens", CRADLE_SCREEN_MODULES)]


def _flattened(routes: Iterable[Any]) -> list[Any]:
    """Every route with its effective path. FastAPI 0.14x keeps an included router
    as one entry in ``app.routes``; ``iter_route_contexts`` opens it, nested
    includes and prefixes too. Older versions copied the routes in already."""
    from fastapi import routing

    walk = getattr(routing, "iter_route_contexts", None)
    return list(walk(list(routes))) if walk is not None else list(routes)


def check_unique_routes(routes: Iterable[Any]) -> None:
    """Refuse two handlers for one method and path — a project route clashing with
    Cradle's, or a router included twice. Path parameter names do not matter:
    ``/a/{id}`` and ``/a/{seat_id}`` are the same route."""
    seen: dict[tuple[str, str], str] = {}
    clashes: list[str] = []
    for route in _flattened(routes):
        methods, path = getattr(route, "methods", None), getattr(route, "path", None)
        if not methods or path is None:
            continue
        shape = re.sub(r"\{[^}]*\}", "{}", path)
        owner = getattr(getattr(route, "endpoint", None), "__module__", "?")
        for method in sorted(methods):
            if method == "HEAD":
                continue
            key = (method, shape)
            if key in seen:
                clashes.append(f"{method} {path} — in {seen[key]} and {owner}")
            else:
                seen[key] = owner
    if clashes:
        raise RuntimeError("two handlers for the same route (CRADLE-DECISIONS.md #67): "
                           + "; ".join(clashes))
