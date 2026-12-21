"""Task 9f — every tool except the memory tools is backed by a capability.

DERIVED FROM docs/reference/AUTHORIZATION.md §4 ("Capabilities, not only service
functions") and CRADLE-DECISIONS.md #12.

The admin catalog is the capability list plus the memory tools. That is the
whole of what anyone can do only if no tool sneaks past it, so a tool must
reach a ``@requires`` function:

- a ``CustomTool(...)`` in ``agent/tools.py`` or ``agent/toolkits/`` must have a
  ``handler`` that resolves to a function carrying ``@requires``;
- an SDK ``BaseTool`` subclass in ``agent/toolkits/`` must call one from
  ``execute``.

Read from the source like the rest of Task 9. A handler it cannot trace — a
lambda, a computed value, a name it cannot resolve — fails rather than passes,
since "could not tell" is not "covered". Memory tools are exempt by name, listed
in ``[tool.cradle.authz] memory_tools``; the SDK's own and ``memory_anchor`` live
outside the scanned folders and need no entry.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator

from scripts.audit_authz import _backend_path, _files_under, _requires_call, parse_authz_config

_TOOL_FILES = ("agent/toolkits/", "agent/tools.py")
_MAX_HOPS = 4  # re-export chains through package __init__ files

_Func = ast.FunctionDef | ast.AsyncFunctionDef


class _Modules:
    """The parsed backend source, addressable by dotted module name."""

    def __init__(self, py_files: dict[str, str]) -> None:
        self._trees: dict[str, ast.Module] = {}
        for key, content in py_files.items():
            path = _backend_path(key)
            if not path.startswith("agent/") or not path.endswith(".py"):
                continue
            dotted = path[:-3].replace("/", ".").removesuffix(".__init__")
            try:
                self._trees[dotted] = ast.parse(content, filename=path)
            except SyntaxError:
                continue

    def tree(self, module: str) -> ast.Module | None:
        return self._trees.get(module)

    def resolve(self, module: str, name: str, hops: int = 0) -> _Func | None:
        """The function ``name`` means inside ``module`` — defined there, or
        imported into it from another backend module."""
        tree = self.tree(module)
        if tree is None or hops > _MAX_HOPS:
            return None
        for node in tree.body:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name:
                return node
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                for alias in node.names:
                    if (alias.asname or alias.name) == name:
                        return self.resolve(node.module, alias.name, hops + 1)
        return None


def _keyword(call: ast.Call, name: str, position: int) -> ast.expr | None:
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return call.args[position] if len(call.args) > position else None


def _literal(node: ast.expr | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _is_capability(modules: _Modules, module: str, node: ast.expr | None) -> bool:
    if not isinstance(node, ast.Name):
        return False
    func = modules.resolve(module, node.id)
    return func is not None and _requires_call(func) is not None


def _custom_tools(tree: ast.Module) -> Iterator[ast.Call]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            target = node.func
            name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
            if name == "CustomTool":
                yield node


def _base_tools(tree: ast.Module) -> Iterator[tuple[ast.ClassDef, str | None]]:
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        bases = {b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "") for b in node.bases}
        if "BaseTool" not in bases:
            continue
        tool_name = next((_literal(s.value) for s in node.body if isinstance(s, ast.Assign)
                          and any(getattr(t, "id", "") == "name" for t in s.targets)), None)
        yield node, tool_name


def _execute_reaches_capability(modules: _Modules, module: str, cls: ast.ClassDef) -> bool:
    execute = next((n for n in cls.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
                    and n.name == "execute"), None)
    if execute is None:
        return False
    return any(isinstance(n, ast.Call) and _is_capability(modules, module, n.func)
               for n in ast.walk(execute))


def check_tools_are_capabilities(py_files: dict[str, str], pyproject_content: str = "") -> list[str]:
    """Task 9f: no tool outside the memory tools reaches the system unguarded."""
    exempt = frozenset(parse_authz_config(pyproject_content).get("memory_tools", []))
    modules = _Modules(py_files)
    failures: list[str] = []
    for path, tree in _files_under(py_files, *_TOOL_FILES):
        module = path[:-3].replace("/", ".").removesuffix(".__init__")
        for call in _custom_tools(tree):
            name = _literal(_keyword(call, "name", 0))
            if name in exempt:
                continue
            if not _is_capability(modules, module, _keyword(call, "handler", 2)):
                failures.append(
                    f"Task 9f: {path}:{call.lineno} tool {name or '<unnamed>'!r} has a handler "
                    "that is not a @requires function. Every tool except the memory tools is "
                    "backed by a capability: point handler at a service function or a "
                    "toolkits/ function declared with @requires (a lambda or computed handler "
                    "cannot be checked), or list a memory tool in [tool.cradle.authz] "
                    "memory_tools."
                )
        if not path.startswith("agent/toolkits/"):
            continue
        for cls, name in _base_tools(tree):
            if name in exempt or _execute_reaches_capability(modules, module, cls):
                continue
            failures.append(
                f"Task 9f: {path}:{cls.lineno} tool {name or cls.name!r} never calls a "
                "@requires function from execute(). Every tool except the memory tools is "
                "backed by a capability: have execute() call the service or toolkits/ function "
                "that declares it, or list a memory tool in [tool.cradle.authz] memory_tools."
            )
    return failures
