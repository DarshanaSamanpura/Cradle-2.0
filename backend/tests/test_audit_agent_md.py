"""Tests for backend/scripts/audit_agent_md.py.

Covers both the purely structural checks — front-matter keys and
``## N. Title`` section headers — and the content-shape checks layered on
top (§13 inline-decisions-table, §6 HippoDb mention, and the required
subsections in §3, §7, §8 and §10). Content/quality (whether a section is
🔴 or filled in) beyond those shapes is out of scope for this script;
that's the BRD interview's job.
"""

from __future__ import annotations

import pytest

from scripts import audit_agent_md as audit

TEMPLATE = (
    "---\n"
    "agent_name: TBD\n"
    "brd_status: pristine\n"
    "---\n"
    "\n"
    "## 1. Identity\n"
    "\n"
    "body\n"
    "\n"
    "## 2. Purpose\n"
    "\n"
    "body\n"
)


# ── parse_front_matter_keys ──────────────────────────────────────────


def test_parse_front_matter_keys_extracts_in_order() -> None:
    assert audit.parse_front_matter_keys(TEMPLATE) == ["agent_name", "brd_status"]


def test_parse_front_matter_keys_empty_without_marker() -> None:
    assert audit.parse_front_matter_keys("no front-matter here\n") == []


# ── parse_sections ───────────────────────────────────────────────────


def test_parse_sections_extracts_numbered_headers() -> None:
    assert audit.parse_sections(TEMPLATE) == {
        "1": "## 1. Identity",
        "2": "## 2. Purpose",
    }


def test_parse_sections_empty_without_any() -> None:
    assert audit.parse_sections("no sections here\n") == {}


# ── find_missing_front_matter_keys ───────────────────────────────────


def test_find_missing_front_matter_keys_reports_gap() -> None:
    incoming = "---\nagent_name: Acorn\n---\nbody\n"
    assert audit.find_missing_front_matter_keys(incoming, TEMPLATE) == ["brd_status"]


def test_find_missing_front_matter_keys_none_when_conformant() -> None:
    assert audit.find_missing_front_matter_keys(TEMPLATE, TEMPLATE) == []


# ── find_missing_sections ────────────────────────────────────────────


def test_find_missing_sections_reports_gap() -> None:
    incoming = "---\nagent_name: TBD\nbrd_status: pristine\n---\n\n## 1. Identity\n\nbody\n"
    assert audit.find_missing_sections(incoming, TEMPLATE) == {"2": "## 2. Purpose"}


def test_find_missing_sections_none_when_conformant() -> None:
    assert audit.find_missing_sections(TEMPLATE, TEMPLATE) == {}


# ── parse_section_bodies ─────────────────────────────────────────────


def test_parse_section_bodies_extracts_text_between_headers() -> None:
    content = "## 1. Identity\n\nline one\nline two\n\n## 2. Purpose\n\nfinal section body\n"
    bodies = audit.parse_section_bodies(content)
    assert bodies["1"] == "\n\nline one\nline two\n\n"
    assert bodies["2"] == "\n\nfinal section body\n"


def test_parse_section_bodies_empty_without_any_sections() -> None:
    assert audit.parse_section_bodies("no sections here\n") == {}


# ── content-shape predicates ──────────────────────────────────────────


def test_has_inline_decisions_table_true_for_markdown_table_rows() -> None:
    body = (
        "\n"
        "| # | Date | Decision |\n"
        "|---|------|----------|\n"
        "| 1 | 2024-01-01 | Use per-user fabric |\n"
        "| 2 | 2024-02-01 | Use JWT auth |\n"
    )
    assert audit.has_inline_decisions_table(body) is True


def test_has_inline_decisions_table_true_for_numbered_dated_bullets() -> None:
    body = "\n1. 2024-01-01 — Use per-user fabric\n2. 2024-02-01 — Use JWT auth\n"
    assert audit.has_inline_decisions_table(body) is True


def test_has_inline_decisions_table_false_for_pointer_sentence() -> None:
    body = (
        "\n**Status:** append-only\n\n"
        "The full log lives in `docs/decisions/DECISIONS.md` — append there, not "
        "here, so this section never grows unbounded inside the BRD.\n"
    )
    assert audit.has_inline_decisions_table(body) is False


def test_has_inline_decisions_table_false_for_single_row() -> None:
    # One row alone isn't enough signal to call it an inline table.
    body = "\n| 1 | 2024-01-01 | Use per-user fabric |\n"
    assert audit.has_inline_decisions_table(body) is False


def test_mentions_hippodb_true_case_insensitive() -> None:
    assert audit.mentions_hippodb("\nThe agent's brain is the HIPPOdb fabric.\n") is True


def test_mentions_hippodb_false_when_absent() -> None:
    body = "\n- **Fabric strategy:** TBD\n- **Conversation log:** Always on.\n"
    assert audit.mentions_hippodb(body) is False


def test_is_open_stub_true_for_red_status() -> None:
    body = "\n**Status:** 🔴 `[OPEN]`\n\n- **Fabric strategy:** TBD\n"
    assert audit.is_open_stub(body) is True


def test_is_open_stub_false_for_wip_or_locked_status() -> None:
    assert audit.is_open_stub("\n**Status:** 🟡 `[WIP]`\n\nbody\n") is False
    assert audit.is_open_stub("\n**Status:** 🟢 `[LOCKED]`\n\nbody\n") is False


def test_is_open_stub_false_when_no_status_marker() -> None:
    assert audit.is_open_stub("\n- **Fabric strategy:** TBD\n") is False


def test_has_frontend_design_subsection_true() -> None:
    body = "\n**Status:** 🟡 `[WIP]`\n\n### Frontend design\n\n- **Design approach:** TBD\n"
    assert audit.has_frontend_design_subsection(body) is True


def test_has_frontend_design_subsection_false_when_missing() -> None:
    body = "\n**Status:** 🟡 `[WIP]`\n\n- **Web UI:** Mandatory.\n"
    assert audit.has_frontend_design_subsection(body) is False


# ── find_content_shape_issues ─────────────────────────────────────────

_GOOD_SHAPED_SECTIONS = (
    "## 6. Memory model\n"
    "\n"
    "- **Fabric strategy:** single — see the HippoDb fabric docs.\n"
    "\n"
    "## 8. Interfaces\n"
    "\n"
    "- **Web UI:** Mandatory.\n"
    "\n"
    "### Frontend design\n"
    "\n"
    "- **Design approach:** preset\n"
    "\n"
    "## 13. Decisions log\n"
    "\n"
    "The full log lives in `docs/decisions/DECISIONS.md` — append there, not here.\n"
)

_BAD_SHAPED_SECTIONS = (
    "## 6. Memory model\n"
    "\n"
    "- **Fabric strategy:** TBD\n"
    "\n"
    "## 8. Interfaces\n"
    "\n"
    "- **Web UI:** Mandatory.\n"
    "\n"
    "## 13. Decisions log\n"
    "\n"
    "| # | Date | Decision |\n"
    "|---|------|----------|\n"
    "| 1 | 2024-01-01 | Use per-user fabric |\n"
    "| 2 | 2024-02-01 | Use JWT auth |\n"
)


def test_find_content_shape_issues_none_when_well_shaped() -> None:
    assert audit.find_content_shape_issues(_GOOD_SHAPED_SECTIONS) == {}


def test_find_content_shape_issues_reports_all_three_distinctly() -> None:
    issues = audit.find_content_shape_issues(_BAD_SHAPED_SECTIONS)
    assert set(issues) == {
        "13_inline_decisions_table",
        "6_missing_hippodb_mention",
        "8_missing_frontend_design_subsection",
    }


def test_find_content_shape_issues_skips_sections_not_present() -> None:
    # None of §6/§8/§13 exist in this doc — nothing to flag as mis-shaped;
    # that's find_missing_sections's job, not this one's.
    assert audit.find_content_shape_issues("## 1. Identity\n\nbody\n") == {}


def test_find_content_shape_issues_skips_untouched_open_stubs() -> None:
    # A pristine, never-interviewed AGENT.md (every section still 🔴 [OPEN],
    # TBD placeholder content) must not fail content-shape checks — that's
    # exactly the "content depth is the interview's job" case root CLAUDE.md's
    # Step 0 already disclaims for the structural checks, and applies equally
    # here. Regression test for a real bug: this fired on this repo's own
    # freshly-generated, brd_status: pristine root AGENT.md.
    pristine = (
        "## 6. Memory model\n"
        "\n"
        "**Status:** 🔴 `[OPEN]`\n"
        "\n"
        "- **Fabric strategy:** TBD (single-shared / per-user)\n"
        "\n"
        "## 8. Interfaces\n"
        "\n"
        "**Status:** 🔴 `[OPEN]`\n"
        "\n"
        "- **Web UI:** Mandatory.\n"
        "\n"
        "## 13. Decisions log\n"
        "\n"
        "**Status:** append-only — never delete, never edit.\n"
        "\n"
        "| # | Date | Decision |\n"
        "|---|------|----------|\n"
        "| 1 | 2024-01-01 | placeholder |\n"
        "| 2 | 2024-02-01 | placeholder |\n"
    )
    # §13 isn't 🔴-gated (it's append-only, never "open"), so its inline-table
    # check still fires — only §6/§8's still-open stubs are exempted here.
    assert set(audit.find_content_shape_issues(pristine)) == {"13_inline_decisions_table"}


# ── main() — exit codes ──────────────────────────────────────────────


@pytest.fixture
def _patch_paths(tmp_path, monkeypatch: pytest.MonkeyPatch):
    def _apply(agent_md_content: str, template_content: str = TEMPLATE):
        agent_md = tmp_path / "AGENT.md"
        template = tmp_path / "agent-md-template.md"
        agent_md.write_text(agent_md_content, encoding="utf-8")
        template.write_text(template_content, encoding="utf-8")
        monkeypatch.setattr(audit, "AGENT_MD", agent_md)
        monkeypatch.setattr(audit, "TEMPLATE_MD", template)

    return _apply


def test_main_returns_0_when_conformant(_patch_paths, capsys) -> None:
    _patch_paths(TEMPLATE)
    assert audit.main() == 0
    assert "conformant" in capsys.readouterr().out


def test_main_returns_1_and_lists_gaps(_patch_paths, capsys) -> None:
    _patch_paths("---\nagent_name: TBD\n---\n\n## 1. Identity\n\nbody\n")
    assert audit.main() == 1
    out = capsys.readouterr().out
    assert "brd_status" in out
    assert "## 2. Purpose" in out


# A template whose §6/§8/§13 are shaped correctly, used to isolate the
# content-shape checks in main() from the structural ones above — an
# AGENT.md built against this template can be structurally conformant
# (every key/section present) while still failing on shape alone.
FULL_TEMPLATE = (
    "---\n"
    "agent_name: TBD\n"
    "brd_status: pristine\n"
    "---\n"
    "\n"
    "## 1. Identity\n"
    "\n"
    "body\n"
    "\n"
    "## 6. Memory model\n"
    "\n"
    "- Uses the HippoDb fabric.\n"
    "\n"
    "## 8. Interfaces\n"
    "\n"
    "- Web UI mandatory.\n"
    "\n"
    "### Frontend design\n"
    "\n"
    "- Design approach: TBD\n"
    "\n"
    "## 13. Decisions log\n"
    "\n"
    "The full log lives in `docs/decisions/DECISIONS.md`.\n"
)


def test_main_returns_0_when_content_shape_also_clean(_patch_paths, capsys) -> None:
    _patch_paths(FULL_TEMPLATE, template_content=FULL_TEMPLATE)
    assert audit.main() == 0
    assert "conformant" in capsys.readouterr().out


def test_main_returns_1_for_content_shape_issue_with_no_structural_gap(
    _patch_paths, capsys
) -> None:
    bad_agent_md = (
        "---\n"
        "agent_name: TBD\n"
        "brd_status: pristine\n"
        "---\n"
        "\n"
        "## 1. Identity\n"
        "\n"
        "body\n"
        "\n"
        "## 6. Memory model\n"
        "\n"
        "- **Fabric strategy:** TBD\n"
        "\n"
        "## 8. Interfaces\n"
        "\n"
        "- Web UI mandatory.\n"
        "\n"
        "## 13. Decisions log\n"
        "\n"
        "| # | Date | Decision |\n"
        "|---|------|----------|\n"
        "| 1 | 2024-01-01 | Use per-user fabric |\n"
        "| 2 | 2024-02-01 | Use JWT auth |\n"
    )
    _patch_paths(bad_agent_md, template_content=FULL_TEMPLATE)
    assert audit.main() == 1
    out = capsys.readouterr().out
    # No structural gaps — every front-matter key and section header is present.
    assert "missing pieces" not in out
    assert "Content shape:" in out
    assert "HippoDb" in out
    assert "inline decisions table" in out
    assert "Frontend design" in out


def test_main_returns_2_when_template_missing(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(audit, "TEMPLATE_MD", tmp_path / "missing-template.md")
    monkeypatch.setattr(audit, "AGENT_MD", tmp_path / "AGENT.md")
    assert audit.main() == 2


def test_main_returns_2_when_agent_md_missing(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    template = tmp_path / "agent-md-template.md"
    template.write_text(TEMPLATE, encoding="utf-8")
    monkeypatch.setattr(audit, "TEMPLATE_MD", template)
    monkeypatch.setattr(audit, "AGENT_MD", tmp_path / "missing-AGENT.md")
    assert audit.main() == 2


# ── required subsections (§3, §7, §10) and the narrowed open-stub rule ─────


def test_has_subsection_matches_heading_case_insensitively() -> None:
    body = "\n**Status:** 🟢 `[LOCKED]`\n\n### organization and AGENTS\n\nrows\n"
    assert audit.has_subsection(body, "Organization and agents") is True
    assert audit.has_subsection(body, "Models") is False


def test_has_subsection_ignores_text_that_is_not_a_heading() -> None:
    body = "\nSee §7 → Models for the settings.\n\n#### Models\n"
    assert audit.has_subsection(body, "Models") is False


def test_is_open_stub_reads_only_the_sections_own_status_line() -> None:
    # A filled-in §8 whose Frontend design subsection is still 🔴 is not an
    # untouched stub: its own status line is 🟡.
    body = (
        "\n**Status:** 🟡 `[WIP]`\n\n- **Web UI:** Mandatory.\n\n"
        "### Frontend design\n\n**Status:** 🔴 `[OPEN]`\n"
    )
    assert audit.is_open_stub(body) is False


def test_is_open_stub_still_true_when_own_status_is_red_and_subsections_follow() -> None:
    body = "\n**Status:** 🔴 `[OPEN]`\n\n### Roles and groups\n\n**Status:** 🔴 `[OPEN]`\n"
    assert audit.is_open_stub(body) is True


def test_red_subsection_no_longer_hides_a_missing_sibling() -> None:
    # Regression: before the narrowed rule, the 🔴 'Roles and groups' made all
    # of §10 count as an open stub, hiding the missing 'Change policy'.
    doc = (
        "## 10. Compliance & safety\n\n**Status:** 🟢 `[LOCKED]`\n\n- **PII handling:** none\n\n"
        "### Roles and groups\n\n**Status:** 🔴 `[OPEN]`\n"
    )
    assert set(audit.find_content_shape_issues(doc)) == {"10_missing_change_policy_subsection",
                                                         "10_missing_tenancy"}


_FILLED_WITHOUT_NEW_SUBSECTIONS = (
    "## 3. User profile\n\n**Status:** 🟢 `[LOCKED]`\n\n- **Who talks to it:** bookkeepers\n\n"
    "## 7. Architecture\n\n**Status:** 🟡 `[WIP]`\n\n- **Fabric strategy:** per-user\n\n"
    "## 10. Compliance & safety\n\n**Status:** 🟢 `[LOCKED]`\n\n- **PII handling:** none\n"
)


def test_filled_sections_without_required_subsections_are_each_reported() -> None:
    issues = audit.find_content_shape_issues(_FILLED_WITHOUT_NEW_SUBSECTIONS)
    assert set(issues) == {
        "3_missing_organization_and_agents_subsection",
        "7_missing_models_subsection",
        "10_missing_roles_and_groups_subsection",
        "10_missing_change_policy_subsection",
        "10_missing_tenancy",
    }
    assert "### Organization and agents" in issues["3_missing_organization_and_agents_subsection"]
    assert "🔴" in issues["7_missing_models_subsection"]


def test_untouched_red_sections_need_no_subsections_yet() -> None:
    doc = _FILLED_WITHOUT_NEW_SUBSECTIONS.replace("🟢 `[LOCKED]`", "🔴 `[OPEN]`")
    # §7 is 🟡 in the template from day one, so it is the only one checked.
    assert set(audit.find_content_shape_issues(doc)) == {"7_missing_models_subsection"}


def test_every_required_subsection_is_in_the_shipped_template() -> None:
    from pathlib import Path

    template = (Path(audit.TEMPLATE_MD)).read_text(encoding="utf-8")
    bodies = audit.parse_section_bodies(template)
    for num, title, _why in audit.REQUIRED_SUBSECTIONS:
        assert audit.has_subsection(bodies[num], title), f"§{num} → {title}"
    assert audit.find_content_shape_issues(template) == {}


def test_previous_template_with_filled_sections_is_told_what_to_add() -> None:
    # An AGENT.md written against the v2.0.0 template, interview done: every
    # new subsection is reported, and nothing else is.
    from pathlib import Path

    template = Path(audit.TEMPLATE_MD).read_text(encoding="utf-8")
    old = template
    for _num, title, _why in audit.REQUIRED_SUBSECTIONS:
        if title != "Frontend design":
            old = old.replace(f"### {title}\n", "")
    old = old.replace("**Status:** 🔴 `[OPEN]`", "**Status:** 🟢 `[LOCKED]`")
    issues = audit.find_content_shape_issues(old)
    assert set(issues) == {
        "3_missing_organization_and_agents_subsection",
        "7_missing_models_subsection",
        "10_missing_roles_and_groups_subsection",
        "10_missing_change_policy_subsection",
        "10_missing_tenancy",
    }
