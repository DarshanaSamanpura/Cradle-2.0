"""Authorization build gates — hardening Task 9, run by ``make audit``.

DERIVED FROM docs/reference/AUTHORIZATION.md §8 (The build gates) and
docs/protocols/HARDENING-TASKS.md Task 9.

The authorization framework rests on invariants a type checker cannot see: that
data is reached through services, that every service entry point is a declared
capability, that the registry matches the code, that a capability's risk class
is not understated, that services stay HTTP-agnostic. Each is checked here by
reading the source — never importing it — so a violation fails the build rather
than shipping.

Every check skips cleanly when there is no ``agent/services/`` to check, the way
``check_sse_proxy_buffering`` skips without an ``nginx.conf``.

Kept out of ``audit_hardening.py``, which calls into it, because that file is
already past the size ``backend/CLAUDE.md`` asks us to split at.
"""

from __future__ import annotations

import ast
import json
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

from scripts.register_functions import RegistryError, collect, render

# ── Shared ───────────────────────────────────────────────────────────

_SERVICES = "agent/services/"
_ADAPTERS = ("agent/routes/", "agent/toolkits/", "agent/tools.py")

_DEFAULT_DB_EXEMPT = frozenset({"agent/routes/auth_routes.py", "agent/routes/dependencies.py"})


def _backend_path(key: str) -> str:
    """``backend\\agent\\x.py`` or ``agent/x.py`` → ``agent/x.py``."""
    posix = PurePosixPath(Path(key).as_posix()).as_posix()
    return posix.split("backend/", 1)[1] if posix.startswith("backend/") else posix


def _files_under(py_files: dict[str, str], *prefixes: str) -> Iterator[tuple[str, ast.Module]]:
    for key, content in sorted(py_files.items()):
        path = _backend_path(key)
        if not any(path.startswith(p) or path == p for p in prefixes):
            continue
        try:
            yield path, ast.parse(content, filename=path)
        except SyntaxError:
            continue  # ruff reports it; this check has nothing to add


def _is_private_module(path: str) -> bool:
    return PurePosixPath(path).name.startswith("_") and PurePosixPath(path).name != "__init__.py"


def _requires_call(func: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.Call | None:
    for decorator in func.decorator_list:
        if isinstance(decorator, ast.Call):
            target = decorator.func
            name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
            if name == "requires":
                return decorator
    return None


def _module_functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]


def parse_authz_config(pyproject_content: str) -> dict[str, list[str]]:
    """``[tool.cradle.authz]`` from pyproject.toml — the declarative exemptions."""
    if not pyproject_content:
        return {}
    try:
        section = tomllib.loads(pyproject_content)["tool"]["cradle"]["authz"]
    except (tomllib.TOMLDecodeError, KeyError):
        return {}
    return {k: [str(v) for v in vs] for k, vs in section.items() if isinstance(vs, list)}


# ── 9a — Adapters reach data only through services ──────────────────

_DB_MODULES = ("psycopg", "psycopg_pool", "agent.db", "agent.transactions")
_DB_NAMES = frozenset({"get_db_conn", "get_db_pool"})


def _touches_db(tree: ast.Module) -> list[str]:
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.startswith(_DB_MODULES)]
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith(_DB_MODULES):
                found.append(node.module)
            elif node.module == "agent":
                found += [f"agent.{a.name}" for a in node.names if a.name in ("db", "transactions")]
        elif isinstance(node, ast.Name) and node.id in _DB_NAMES:
            found.append(node.id)
    return sorted(set(found))


def check_adapter_isolation(py_files: dict[str, str], pyproject_content: str = "") -> list[str]:
    """Routes, toolkits and tools.py must not touch the database themselves.

    The adapters are thin: parse, call a service, shape. A route that queries
    directly is a path to data no capability guards. The framework's own
    machinery — ``authz/``, ``events/``, ``db.py``, ``transactions.py``,
    ``server.py`` — is what does the guarding and is not an adapter. Exemptions
    are declared in ``[tool.cradle.authz] adapter_db_access``: ``auth_routes.py``
    queries users before any principal exists, and ``dependencies.py`` provides
    the connection.
    """
    if not any(_backend_path(k).startswith(_SERVICES) for k in py_files):
        return []
    configured = parse_authz_config(pyproject_content).get("adapter_db_access")
    exempt = frozenset(configured) if configured is not None else _DEFAULT_DB_EXEMPT
    failures: list[str] = []
    for path, tree in _files_under(py_files, *_ADAPTERS):
        if path in exempt:
            continue
        touched = _touches_db(tree)
        if touched:
            failures.append(
                f"Task 9a: {path} reaches the database directly ({', '.join(touched)}). "
                "Adapters call services, which carry the capability check; move the query "
                "into agent/services/, or declare the file in [tool.cradle.authz] "
                "adapter_db_access in pyproject.toml if it genuinely runs before a principal "
                "exists."
            )
    return failures


# ── 9b — Every public service function is a declared capability ─────


def check_service_entry_points(py_files: dict[str, str]) -> list[str]:
    """Every public function in a public ``services/`` module carries ``@requires``
    and takes ``principal`` first.

    ``@requires`` enforces the principal parameter at import time; this catches
    it at build time, and catches the worse case — a public service function with
    no ``@requires`` at all, which is an entry point no capability guards. Helpers
    belong in a private function (``_name``) or a private module (``_name.py``).
    """
    failures: list[str] = []
    for path, tree in _files_under(py_files, _SERVICES):
        if _is_private_module(path):
            continue
        for func in _module_functions(tree):
            if func.name.startswith("_"):
                continue
            where = f"{path}:{func.lineno} {func.name}"
            if _requires_call(func) is None:
                failures.append(
                    f"Task 9b: {where} is a public service function without @requires — an "
                    "entry point no capability guards. Declare the capability, or make it "
                    "private (_name, or a _module.py)."
                )
                continue
            params = [*func.args.posonlyargs, *func.args.args]
            if not params or params[0].arg != "principal":
                failures.append(f"Task 9b: {where} must take `principal` as its first "
                                "positional parameter.")
    return failures


# ── 9c — The registry matches the code ──────────────────────────────


def check_registry_in_sync(agent_dir: Path, registry_path: Path) -> list[str]:
    """``registry.json`` is exactly what ``make register-functions`` would write.

    Both directions: a declared capability missing from the file is ungrantable
    and its events uncatalogued; one in the file but gone from the code is
    retired at the next startup, taking effect nobody reviewed.
    """
    has_code = (agent_dir / "services").is_dir() or (agent_dir / "toolkits").is_dir()
    if not has_code and not registry_path.exists():
        return []
    try:
        declared = collect(agent_dir)
    except RegistryError as err:
        return [f"Task 9c: {err}"]
    expected = render(declared)
    actual = registry_path.read_text(encoding="utf-8") if registry_path.exists() else ""
    if actual == expected:
        return []
    stored = {c["key"] for c in json.loads(actual).get("capabilities", [])} if actual else set()
    keys = {c.key for c in declared}
    detail = "; ".join(filter(None, [
        f"declared but unregistered: {', '.join(sorted(keys - stored))}" if keys - stored else "",
        f"registered but gone from code: {', '.join(sorted(stored - keys))}"
        if stored - keys else "",
    ])) or "entries differ (risk class, description or location)"
    return [f"Task 9c: {registry_path.name} is out of date — {detail}. "
            "Run `make register-functions` and commit the result with the code."]


# ── 9d — A risk class is never lower than the code evidences ────────

_RISK_ORDER = {"read": 0, "write": 1, "irreversible": 2, "external": 3}
_WRITE_SQL = re.compile(r"\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|MERGE\s+INTO)\b",
                        re.IGNORECASE)
_DESTRUCTIVE_SQL = re.compile(r"\b(DROP\s+(TABLE|SCHEMA|DATABASE)|TRUNCATE)\b", re.IGNORECASE)
_OUTBOUND = frozenset({"httpx", "requests", "urllib", "aiohttp", "smtplib", "boto3", "socket"})


def _outbound_aliases(tree: ast.Module) -> set[str]:
    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            aliases |= {a.asname or a.name.split(".")[0]
                        for a in node.names if a.name.split(".")[0] in _OUTBOUND}
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in _OUTBOUND:
                aliases |= {a.asname or a.name for a in node.names}
    return aliases


def _strings(func: ast.AST) -> Iterator[str]:
    body = getattr(func, "body", [])
    docstring = (body[0].value if body and isinstance(body[0], ast.Expr)
                 and isinstance(body[0].value, ast.Constant) else None)
    for node in ast.walk(func):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node is not docstring:
            yield node.value


def _evidence(func: ast.AST, outbound: set[str]) -> tuple[str, str] | None:
    """The strongest risk the body evidences, and why."""
    for node in ast.walk(func):
        if isinstance(node, ast.Name) and node.id in outbound:
            return "external", f"uses {node.id}"
    for text in _strings(func):
        if _DESTRUCTIVE_SQL.search(text):
            return "irreversible", "runs DROP/TRUNCATE"
    for text in _strings(func):
        match = _WRITE_SQL.search(text)
        if match:
            return "write", f"runs {match.group(1).split()[0].upper()}"
    return None


def _reachable(func: ast.FunctionDef | ast.AsyncFunctionDef,
               local: dict[str, ast.FunctionDef | ast.AsyncFunctionDef]) -> list[ast.AST]:
    """``func`` and every module-local function it calls, transitively."""
    seen: dict[str, ast.AST] = {func.name: func}
    frontier: list[ast.AST] = [func]
    while frontier:
        for node in ast.walk(frontier.pop()):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                callee = local.get(node.func.id)
                if callee is not None and callee.name not in seen:
                    seen[callee.name] = callee
                    frontier.append(callee)
    return list(seen.values())


def _declared_risk(call: ast.Call) -> str | None:
    for kw in call.keywords:
        if kw.arg == "risk" and isinstance(kw.value, ast.Constant):
            return str(kw.value.value)
    return None


def check_risk_floor(py_files: dict[str, str]) -> list[str]:
    """A declared ``risk_class`` must not be lower than the code evidences.

    The label is a claim that containment — hard gates for agent principals —
    relies on, so it is checked rather than trusted: a function labelled ``read``
    whose body writes, or that calls out of the process, fails the build. The
    evidence is read from the function and every module-local helper it calls.
    It is a floor, not a verdict: raising a class is always allowed, and an
    unclassified capability (no ``risk``) is already treated as most restrictive.

    Not seen: work done in another module the function calls. Keep writes in
    the service module that declares them, or classify conservatively.
    """
    failures: list[str] = []
    for path, tree in _files_under(py_files, _SERVICES, "agent/toolkits/"):
        local = {f.name: f for f in _module_functions(tree)}
        outbound = _outbound_aliases(tree)
        for func in local.values():
            call = _requires_call(func)
            declared = None if call is None else _declared_risk(call)
            if declared not in _RISK_ORDER:
                continue
            strongest: tuple[str, str] | None = None
            for part in _reachable(func, local):
                found = _evidence(part, outbound)
                if found and (strongest is None or _RISK_ORDER[found[0]] > _RISK_ORDER[strongest[0]]):
                    strongest = found
            if strongest and _RISK_ORDER[strongest[0]] > _RISK_ORDER[declared]:  # type: ignore[index]
                failures.append(
                    f"Task 9d: {path}:{func.lineno} {func.name} declares risk={declared!r} but "
                    f"{strongest[1]}, which is at least {strongest[0]!r}. Raise the risk class."
                )
    return failures


# ── 9e — Services never speak HTTP ──────────────────────────────────


def check_no_http_in_services(py_files: dict[str, str]) -> list[str]:
    """No ``HTTPException`` — or any FastAPI/Starlette import — under ``services/``.

    A service is called from HTTP routes and agent tools alike; only the adapter
    knows whether a refusal is a 403 or a tool-error shape. Services raise the
    domain exceptions in ``agent/services/errors.py``.
    """
    failures: list[str] = []
    for path, tree in _files_under(py_files, _SERVICES):
        offending: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and \
                    node.module.split(".")[0] in ("fastapi", "starlette"):
                offending.add(f"imports {node.module}")
            elif isinstance(node, ast.Import):
                offending |= {f"imports {a.name}" for a in node.names
                              if a.name.split(".")[0] in ("fastapi", "starlette")}
            elif isinstance(node, ast.Name) and node.id == "HTTPException":
                offending.add("uses HTTPException")
        if offending:
            failures.append(
                f"Task 9e: {path} {', '.join(sorted(offending))}. Services raise domain "
                "exceptions (agent/services/errors.py); routes translate them to HTTP."
            )
    return failures


# ── Orchestration ────────────────────────────────────────────────────


def run(py_files: dict[str, str], pyproject_content: str = "") -> list[str]:
    """The source-reading checks. 9c reads the filesystem and runs separately."""
    from scripts.audit_authz_tools import check_tools_are_capabilities

    return [
        *check_adapter_isolation(py_files, pyproject_content),
        *check_service_entry_points(py_files),
        *check_risk_floor(py_files),
        *check_no_http_in_services(py_files),
        *check_tools_are_capabilities(py_files, pyproject_content),
        *check_outside_is_not_transactional(py_files),
    ]


# ── 9g — Capabilities working outside the system hold no transaction ──


def _decorated(func: ast.FunctionDef | ast.AsyncFunctionDef, name: str) -> bool:
    return any((d.attr if isinstance(d, ast.Attribute) else getattr(d, "id", "")) == name
               for d in func.decorator_list)


def _is_outside(call: ast.Call) -> bool:
    for kw in call.keywords:
        if kw.arg == "outside" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
            return True
    return _declared_risk(call) == "external"


def check_outside_is_not_transactional(py_files: dict[str, str]) -> list[str]:
    """A capability that calls a model or an outside service (``outside=True``, or
    ``risk="external"``) must not be ``@transactional``: that would hold a
    connection — and whatever it locked — for the whole outside call
    (CRADLE-DECISIONS.md #47, #63). Its reads and writes go in short
    ``@transactional`` helpers around the outside call."""
    failures: list[str] = []
    for path, tree in _files_under(py_files, _SERVICES, "agent/toolkits/"):
        for func in _module_functions(tree):
            call = _requires_call(func)
            if call is not None and _is_outside(call) and _decorated(func, "transactional"):
                failures.append(
                    f"Task 9g: {path}:{func.lineno} {func.name} works outside the system "
                    "(outside=True or risk='external') but is @transactional — it would hold "
                    "a connection through the outside call. Drop @transactional and put its "
                    "reads and writes in short @transactional helpers around the call.")
    return failures
