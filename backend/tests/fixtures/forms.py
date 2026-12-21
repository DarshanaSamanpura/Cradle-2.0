"""The example fillable form the screen tests declare (CRADLE-DECISIONS.md #101)."""

from __future__ import annotations

import pytest

from agent.screens import forms

#: Its tools are the fixture AP's read tools; matching an invoice is what opens it.
EXAMPLE_FORM = forms.Form(
    id="example_estimate", title="Estimate",
    tools=("read_invoice", "read_purchase_order"),
    fields=("labour_hours", "notes", "price"),
    opens_with="example_invoice:match", never_teach=("price",))


def declare(monkeypatch: pytest.MonkeyPatch, *declared: forms.Form) -> None:
    """Make ``declared`` the project's forms for one test — and only them: a
    project's own form modules are not imported while it runs."""
    monkeypatch.setattr(forms, "_FORMS", {f.id: f for f in declared})
    monkeypatch.setattr("agent.discovery.import_project_forms", lambda: [])
