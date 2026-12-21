#!/usr/bin/env python3
"""Generate the capability registry from the code that declares it.

Run:
    make register-functions          # regenerate agent/authz/registry.json
    python -m scripts.register_functions --check   # fail if it is out of date

Walks ``agent/services/`` and ``agent/toolkits/`` and collects every
``@requires`` declaration, writing them — and the events they emit — to
``agent/authz/registry.json``. The backend reconciles that file into
``system_functions`` and ``system_events`` at startup.

**Parsed, never imported.** Importing the modules would need a configured
environment and a reachable database, which would stop the build gate running on
a fresh clone or in CI. Reading the AST costs nothing and works anywhere. The
price is that a capability key must be a string literal — a key computed at
runtime cannot be resolved statically, and is rejected with that explanation
rather than silently omitted.

Not every capability is a service function: a PDF generator, an image
interpreter or OS access lives in ``toolkits/``, touches no business entity, and
still needs granting and auditing. ``kind`` records which is which.

DERIVED FROM docs/reference/AUTHORIZATION.md §4.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from agent.authz.registry import CapabilityRecord, derive_events

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
AGENT = BACKEND / "agent"
REGISTRY_PATH = AGENT / "authz" / "registry.json"

# Where capabilities may live, and what kind each location declares.
_ROOTS = {"services": "service", "toolkits": "tool"}

_DECORATOR = "requires"
REGISTRY_VERSION = 1


class RegistryError(Exception):
    """A declaration that cannot be turned into a registry entry."""


def _module_path(path: Path, base: Path) -> str:
    """The dotted module name for a file, relative to ``base`` — the directory
    holding ``agent/``, which is backend/ for this project.

    Resolved first: callers may pass a relative root (the tests do), and
    `relative_to` compares paths textually rather than by location.
    """
    return ".".join(path.resolve().relative_to(base.resolve()).with_suffix("").parts)


def _decorator_call(node: ast.AST) -> ast.Call | None:
    """The ``@requires(...)`` call on a definition, if it carries one."""
    if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return None
    for decorator in node.decorator_list:
        if not isinstance(decorator, ast.Call):
            continue
        func = decorator.func
        name = (
            func.id if isinstance(func, ast.Name)
            else func.attr if isinstance(func, ast.Attribute)
            else None
        )
        if name == _DECORATOR:
            return decorator
    return None


def _literal(node: ast.AST, *, what: str, where: str) -> str:
    if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
        raise RegistryError(
            f"{where}: {what} must be a string literal. The registry is built by "
            "reading the source, not by importing it, so a value computed at "
            "runtime cannot be resolved"
        )
    return node.value


def _describe(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """The docstring's first paragraph, on one line — what an administrator reads
    in a list. A paragraph rather than a line, since a summary wrapped at the
    line limit would otherwise be cut mid-sentence."""
    doc = ast.get_docstring(node)
    if not doc:
        return None
    paragraph = doc.strip().split("\n\n", 1)[0]
    return " ".join(line.strip() for line in paragraph.splitlines()).strip() or None


def _literals(node: ast.AST, *, what: str, where: str) -> tuple[str, ...]:
    if not isinstance(node, ast.Tuple | ast.List):
        raise RegistryError(f"{where}: {what} must be a literal tuple of strings")
    return tuple(_literal(e, what=what, where=where) for e in node.elts)


def _declaration(call: ast.Call, where: str) -> dict[str, Any]:
    """The keyword arguments of one ``@requires`` call, as registry fields."""
    out: dict[str, Any] = {}
    for kw in call.keywords:
        if kw.arg in ("risk", "entity", "entity_from_result"):
            field = "risk_class" if kw.arg == "risk" else kw.arg
            out[field] = _literal(kw.value, what=kw.arg, where=where)
        elif kw.arg == "audit_fields":
            out["audit_fields"] = _literals(kw.value, what="audit_fields", where=where)
        elif kw.arg in ("ledger", "related"):
            out[kw.arg] = _mapping(kw.value, what=kw.arg, where=where)
        elif kw.arg in ("preauthorizable", "outside"):
            if not isinstance(kw.value, ast.Constant) or not isinstance(kw.value.value, bool):
                raise RegistryError(f"{where}: {kw.arg} must be True or False")
            out[kw.arg] = kw.value.value
    if out.get("risk_class") == "external":
        out["outside"] = True  # implied, as at runtime
    return out


def _mapping(node: ast.AST, *, what: str, where: str) -> dict[str, str | float]:
    """A literal dict of string keys to strings or numbers."""
    if not isinstance(node, ast.Dict) or any(k is None for k in node.keys):
        raise RegistryError(f"{where}: {what} must be a literal dict")
    out: dict[str, str | float] = {}
    for k, v in zip(node.keys, node.values, strict=True):
        assert k is not None  # nosec B101 — checked above
        is_number = isinstance(v, ast.Constant) and isinstance(v.value, int | float) and not (
            isinstance(v.value, bool))
        out[_literal(k, what=what, where=where)] = (
            v.value if is_number else _literal(v, what=what, where=where))  # type: ignore[union-attr,attr-defined]
    return out


def _capabilities_in(path: Path, kind: str, base: Path) -> list[CapabilityRecord]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    module = _module_path(path, base)
    found: list[CapabilityRecord] = []
    for node in ast.walk(tree):
        call = _decorator_call(node)
        if call is None:
            continue
        assert isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        where = f"{module}.{node.name}"
        if not call.args:
            raise RegistryError(f"{where}: @requires needs a capability key")
        key = _literal(call.args[0], what="the capability key", where=where)
        found.append(
            CapabilityRecord(
                key=key,
                kind=kind,
                module=module,
                function=node.name,
                description=_describe(node),
                **_declaration(call, where),
            )
        )
    return found


def collect(agent_dir: Path | None = None) -> list[CapabilityRecord]:
    """Every capability declared under services/ and toolkits/, sorted by key."""
    root = agent_dir or AGENT
    found: list[CapabilityRecord] = []
    for folder, kind in _ROOTS.items():
        directory = root / folder
        if not directory.is_dir():
            continue  # Cradle itself ships neither; a project grows them
        for path in sorted(directory.rglob("*.py")):
            found.extend(_capabilities_in(path, kind, root.parent))

    seen: dict[str, CapabilityRecord] = {}
    for record in found:
        clash = seen.get(record.key)
        if clash is not None:
            raise RegistryError(
                f"capability key {record.key!r} is declared twice: "
                f"{clash.module}.{clash.function} and {record.module}.{record.function}. "
                "The key is an identity, so two capabilities sharing one would make "
                "a grant ambiguous about what it permits"
            )
        seen[record.key] = record
    return sorted(seen.values(), key=lambda c: c.key)


def render(capabilities: list[CapabilityRecord]) -> str:
    """The registry file's contents. Deterministic, so the diff is reviewable."""
    payload = {
        "version": REGISTRY_VERSION,
        "capabilities": [asdict(c) for c in capabilities],
        "events": [asdict(e) for e in derive_events(capabilities)],
    }
    return json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero if the registry is out of date instead of writing it",
    )
    args = parser.parse_args(argv)

    try:
        capabilities = collect()
    except RegistryError as err:
        print(f"register-functions: {err}", file=sys.stderr)
        return 1

    rendered = render(capabilities)
    current = REGISTRY_PATH.read_text(encoding="utf-8") if REGISTRY_PATH.exists() else None

    if args.check:
        if current == rendered:
            print(f"register-functions: registry is up to date ({len(capabilities)} capabilities)")
            return 0
        print(
            "register-functions: agent/authz/registry.json is out of date.\n"
            "Run `make register-functions` and commit the result — a capability "
            "that is not in the registry is denied to every principal.",
            file=sys.stderr,
        )
        return 1

    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(rendered, encoding="utf-8")
    events = len(derive_events(capabilities))
    print(
        f"register-functions: wrote {len(capabilities)} capabilities and "
        f"{events} events to {REGISTRY_PATH.relative_to(BACKEND)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
