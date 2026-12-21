"""Names the tests declare never collide with a project's (the pilot's F23).

Capabilities, piles, facts, case records and gap topics live in global registries that refuse
a name declared twice. A project's tests import its own services beside Cradle's
fixtures, so a fixture declaring ``invoice:read`` breaks every project that has
invoices. Cradle models no business domain: what its tests declare is a stand-in,
and says so with the ``example_`` prefix (CRADLE-DECISIONS.md #64).
"""

from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parent
REGISTRIES = {"requires", "pile", "fact", "case_record"}
#: Registries filled by a call rather than a decorator.
CALLS = {"declare_gap"}
PREFIX = "example_"


def _declared(path: Path) -> list[tuple[int, str, str]]:
    found: list[tuple[int, str, str]] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and node.args:
            name = node.func.attr if isinstance(node.func, ast.Attribute) else \
                getattr(node.func, "id", "")
            first = node.args[0]
            if name in CALLS and isinstance(first, ast.Constant) and isinstance(first.value, str):
                found.append((node.lineno, name, first.value))
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not decorator.args:
                continue
            func = decorator.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            first = decorator.args[0]
            if name in REGISTRIES and isinstance(first, ast.Constant) and isinstance(first.value, str):
                found.append((node.lineno, name, first.value))
    return found


def test_every_name_a_test_declares_is_reserved() -> None:
    wrong = [f"{path.relative_to(TESTS)}:{line} @{kind}({value!r})"
             for path in sorted(TESTS.rglob("*.py"))
             for line, kind, value in _declared(path)
             if not value.startswith(PREFIX)]
    assert not wrong, ("test declarations must use the 'example_' prefix so they never collide "
                       "with a project's names:\n" + "\n".join(wrong))


def test_the_check_sees_declarations() -> None:
    fixture = TESTS / "fixtures" / "services" / "ap" / "__init__.py"
    kinds = {kind for _, kind, _ in _declared(fixture)}
    assert kinds == REGISTRIES | CALLS
