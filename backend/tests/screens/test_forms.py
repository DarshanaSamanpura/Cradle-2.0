"""Declaring fillable forms, and the startup check that refuses a wrong one
(CRADLE-DECISIONS.md #101)."""

from __future__ import annotations

import ast
import dataclasses
import importlib.util
from pathlib import Path

import pytest

from agent import discovery
from agent.screens import forms
from tests.fixtures.forms import EXAMPLE_FORM, declare
from tests.fixtures.services import ap


def test_the_example_form_passes_the_check() -> None:
    assert forms.problems(EXAMPLE_FORM, ap.TOOLS) == []
    assert forms.tool_capabilities(EXAMPLE_FORM, ap.TOOLS) == {
        "read_invoice": "example_invoice:read",
        "read_purchase_order": "example_purchase_order:read"}


def test_a_form_whose_tool_writes_is_refused() -> None:
    writes = dataclasses.replace(EXAMPLE_FORM, tools=("read_invoice", "match_invoice"))
    assert forms.problems(writes, ap.TOOLS) == [
        "form 'example_estimate': tool 'match_invoice' needs example_invoice:match, "
        "which is write; a form's tools only read"]


def test_unknown_tools_capabilities_and_fields_are_named() -> None:
    wrong = dataclasses.replace(EXAMPLE_FORM, tools=("example_no_such_tool",),
                                opens_with="example_nothing:open", never_teach=("total",))
    assert forms.problems(wrong, ap.TOOLS) == [
        "form 'example_estimate': tool 'example_no_such_tool' is not a declared project tool",
        "form 'example_estimate': opens_with 'example_nothing:open' is not a declared "
        "capability",
        "form 'example_estimate': never_teach 'total' is not one of its fields"]


def test_startup_stops_on_a_wrong_declaration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("agent.tools.TOOLS", ap.TOOLS)
    declare(monkeypatch, EXAMPLE_FORM)
    assert forms.load() == [EXAMPLE_FORM]
    declare(monkeypatch, dataclasses.replace(EXAMPLE_FORM, tools=("match_invoice",)))
    with pytest.raises(forms.FormError, match="a form's tools only read"):
        forms.load()


def test_a_form_is_declared_once(monkeypatch: pytest.MonkeyPatch) -> None:
    declare(monkeypatch)
    forms.register_form(EXAMPLE_FORM)
    assert forms.get("example_estimate") is EXAMPLE_FORM
    with pytest.raises(forms.FormError, match="declared twice"):
        forms.register_form(EXAMPLE_FORM)


def test_cradles_own_screen_modules_declare_no_forms() -> None:
    """Forms are the project's: no Cradle module registers one, and none is
    imported as a project's. A project's own form modules may exist beside them."""
    for name in sorted(discovery.CRADLE_SCREEN_MODULES):
        spec = importlib.util.find_spec(f"agent.screens.{name}")
        assert spec is not None and spec.origin is not None, name
        calls = [node for node in ast.walk(ast.parse(Path(spec.origin).read_text("utf-8")))
                 if isinstance(node, ast.Call) and getattr(node.func, "id", None)
                 in {"register_form"}]
        assert calls == [], name
    project = {n.rsplit(".", 1)[-1] for n in discovery.import_project_forms()}
    assert not project & discovery.CRADLE_SCREEN_MODULES
