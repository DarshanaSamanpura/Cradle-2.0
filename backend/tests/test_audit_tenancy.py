"""``make audit`` Task 11 and the AGENT.md §10 Tenancy line (CRADLE-DECISIONS.md #53)."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import audit_agent_md, audit_tenancy

_ROOT = Path(__file__).resolve().parent.parent.parent


def _agent_md(tenancy_line: str, status: str = "🟢 `[LOCKED]`") -> str:
    return (f"## 9. Something\n\nx\n\n## 10. Compliance & safety\n\n**Status:** {status}\n\n"
            f"- **PII handling:** none\n\n### Roles and groups\n\n**Status:** {status}\n\n"
            f"{tenancy_line}\n\n### Change policy\n\n**Status:** {status}\n\n"
            "## 11. Integrations\n\n- **Tenancy:** multi\n")


@pytest.mark.parametrize(("line", "expected"), [
    ("- **Tenancy:** multi — two garages", "multi"),
    ("- **Tenancy:** `single`", "single"),
    ("- **Tenancy:** Multi", "multi"),
    ("- **Tenancy:** TBD — `single` or `multi`", None),
    ("- something else", None),  # §11's line does not count
])
def test_the_declared_tenancy_is_read_from_section_10(line: str, expected: str | None) -> None:
    assert audit_tenancy.declared_tenancy(_agent_md(line)) == expected


def test_a_multi_tenant_project_must_install_a_verifier() -> None:
    md = _agent_md("- **Tenancy:** multi")
    seam = {"agent/authz/tenancy.py": "def install_email_verifier(verifier): ..."}
    failures = audit_tenancy.run(md, seam)
    assert len(failures) == 1 and failures[0].startswith("Task 11")
    project = {**seam, "agent/verify.py": "tenancy.install_email_verifier(check)"}
    assert audit_tenancy.run(md, project) == []


def test_a_single_tenant_or_undecided_project_needs_none() -> None:
    assert audit_tenancy.run(_agent_md("- **Tenancy:** single"), {}) == []
    assert audit_tenancy.run(_agent_md("- **Tenancy:** TBD"), {}) == []


def test_a_filled_section_10_must_declare_its_tenancy() -> None:
    issues = audit_agent_md.find_content_shape_issues(_agent_md("- **Tenancy:** TBD"))
    assert "10_missing_tenancy" in issues
    assert "10_missing_tenancy" not in audit_agent_md.find_content_shape_issues(
        _agent_md("- **Tenancy:** single"))
    assert "10_missing_tenancy" not in audit_agent_md.find_content_shape_issues(
        _agent_md("- **Tenancy:** TBD", status="🔴 `[OPEN]`"))


def test_the_template_asks_for_it() -> None:
    # The template only — a project's own AGENT.md says single or multi once locked.
    template = (_ROOT / "docs" / "templates" / "agent-md-template.md").read_text(encoding="utf-8")
    assert "- **Tenancy:** TBD" in template and "Task 11" in template
    assert audit_tenancy.declared_tenancy(template) is None
