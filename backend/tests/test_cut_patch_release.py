"""Tests for backend/scripts/cut_patch_release.py.

Two layers: fast unit tests for the pure helpers (`_is_project_owned`,
`_strip_module_docstring`), and real-git integration tests that build an
actual two-tag "Cradle" fixture repo, generate a patch script from it,
confirm the output is syntactically valid Python, and run it against a
separate "downstream project" fixture repo — the full round trip a real
patch release goes through, mirroring test_fix_decisions.py's approach.
"""

from __future__ import annotations

import py_compile
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import cut_patch_release as cpr

# ── unit: _is_project_owned ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "path",
    [
        "AGENT.md",
        "docs/decisions/DECISIONS.md",
        "DEVELOPMENT_PLAN.md",
        "docs/plans/phase-1.md",
        "backend/.env",
        "backend/app.db",
    ],
)
def test_is_project_owned_true_for_denylisted_paths(path: str) -> None:
    assert cpr._is_project_owned(path) is True


@pytest.mark.parametrize(
    "path",
    [
        "backend/scripts/audit_hardening.py",
        "docs/protocols/LOGGING.md",
        "frontend/src/pages/Chat.tsx",
        "Makefile",
        "CLAUDE.md",
        "docs/plans-adjacent-but-not-really.md",  # must not prefix-match "docs/plans/"
    ],
)
def test_is_project_owned_false_for_template_paths(path: str) -> None:
    assert cpr._is_project_owned(path) is False


def test_check_scope_raises_listing_every_violation() -> None:
    changes = [("M", "AGENT.md"), ("M", "backend/scripts/x.py"), ("A", "docs/plans/p1.md")]
    with pytest.raises(cpr.PatchScopeError) as exc_info:
        cpr.check_scope(changes)
    message = str(exc_info.value)
    assert "AGENT.md" in message
    assert "docs/plans/p1.md" in message
    assert "backend/scripts/x.py" not in message  # not a violation, shouldn't be listed


def test_check_scope_passes_when_nothing_project_owned() -> None:
    cpr.check_scope([("M", "backend/scripts/x.py"), ("A", "docs/protocols/NEW.md")])  # no raise


# ── unit: _strip_module_docstring ───────────────────────────────────────


def test_strip_module_docstring_removes_leading_docstring() -> None:
    source = '"""A docstring."""\n\nfrom __future__ import annotations\n\nx = 1\n'
    stripped = cpr._strip_module_docstring(source)
    assert "A docstring" not in stripped
    assert "from __future__ import annotations" in stripped
    assert "x = 1" in stripped


def test_strip_module_docstring_leaves_source_with_no_docstring_untouched() -> None:
    source = "x = 1\ny = 2\n"
    assert cpr._strip_module_docstring(source) == source


def test_strip_module_docstring_output_is_still_valid_python(tmp_path) -> None:
    source = '"""Doc."""\n\nimport sys\n\n\ndef f() -> int:\n    return 1\n'
    stripped = cpr._strip_module_docstring(source)
    compile(stripped, "<test>", "exec")  # raises SyntaxError if invalid


def test_embedding_two_docstrings_would_break_future_import_without_stripping() -> None:
    # Regression guard for the actual bug this function exists to fix:
    # confirms the *unstripped* combination really is invalid syntax, so
    # the stripping step is provably load-bearing, not just defensive.
    combined = (
        '"""Outer docstring."""\n\n'
        '"""Inner docstring."""\n\n'
        "from __future__ import annotations\n"
    )
    with pytest.raises(SyntaxError):
        compile(combined, "<test>", "exec")


# ── integration: real two-tag fixture repo -> generate -> apply ────────


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)


@pytest.fixture
def cradle_fixture(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """A real 2-tag git repo standing in for Cradle, wired as cpr.ROOT.

    v1.1.1: backend/scripts/tool.py + docs/protocols/GUIDE.md
    v1.1.2: both modified, plus a new docs/protocols/NEW-THING.md
    """
    repo = tmp_path / "cradle-fixture"
    repo.mkdir()
    (repo / "backend/scripts").mkdir(parents=True)
    (repo / "docs/protocols").mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t.com")
    _git(repo, "config", "user.name", "T")

    (repo / "backend/scripts/tool.py").write_text("old infra content\n", encoding="utf-8")
    (repo / "docs/protocols/GUIDE.md").write_text("old docs content\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "v1.1.1")
    _git(repo, "tag", "v1.1.1")

    (repo / "backend/scripts/tool.py").write_text("new infra content, fixed a bug\n", encoding="utf-8")
    (repo / "docs/protocols/GUIDE.md").write_text("new docs content\n", encoding="utf-8")
    (repo / "docs/protocols/NEW-THING.md").write_text("brand new upstream file\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "v1.1.2")
    _git(repo, "tag", "v1.1.2")

    monkeypatch.setattr(cpr, "ROOT", repo)
    return repo


def _make_downstream(tmp_path, name: str, cradle_version: str = "v1.1.1") -> Path:
    repo = tmp_path / name
    (repo / "backend/scripts").mkdir(parents=True)
    (repo / "docs/protocols").mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "dev@dev.com")
    _git(repo, "config", "user.name", "Dev")
    (repo / "AGENT.md").write_text(
        f"---\ncradle_version: {cradle_version}             # don't hand-edit.\n---\n", encoding="utf-8"
    )
    (repo / "backend/scripts/tool.py").write_text("old infra content\n", encoding="utf-8")
    (repo / "docs/protocols/GUIDE.md").write_text("old docs content\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def test_generated_patch_is_syntactically_valid_python(cradle_fixture, tmp_path) -> None:
    out = cpr.generate("v1.1.1", "v1.1.2", tmp_path / "patch.py")
    py_compile.compile(str(out), doraise=True)


def test_generated_patch_applies_cleanly_to_untouched_downstream_project(cradle_fixture, tmp_path) -> None:
    out = cpr.generate("v1.1.1", "v1.1.2", tmp_path / "patch.py")
    downstream = _make_downstream(tmp_path, "downstream")

    result = subprocess.run(
        [sys.executable, str(out)], cwd=downstream, capture_output=True, text=True
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (downstream / "backend/scripts/tool.py").read_text() == "new infra content, fixed a bug\n"
    assert (downstream / "docs/protocols/GUIDE.md").read_text() == "new docs content\n"
    assert (downstream / "docs/protocols/NEW-THING.md").read_text() == "brand new upstream file\n"
    assert "cradle_version: v1.1.2" in (downstream / "AGENT.md").read_text()


def test_generated_patch_conflicts_on_a_genuinely_customized_file(cradle_fixture, tmp_path) -> None:
    out = cpr.generate("v1.1.1", "v1.1.2", tmp_path / "patch.py")
    downstream = _make_downstream(tmp_path, "downstream")
    # Dev customized the exact same file Cradle's patch also touched.
    (downstream / "backend/scripts/tool.py").write_text("dev's own customization\n", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(out)], cwd=downstream, capture_output=True, text=True
    )

    assert result.returncode == 1
    tool_content = (downstream / "backend/scripts/tool.py").read_text()
    assert "<<<<<<< yours" in tool_content
    assert "dev's own customization" in tool_content
    assert "new infra content, fixed a bug" in tool_content
    # GUIDE.md was untouched by the dev — still merges clean despite the
    # conflict elsewhere, and cradle_version still bumps.
    assert (downstream / "docs/protocols/GUIDE.md").read_text() == "new docs content\n"
    assert "cradle_version: v1.1.2" in (downstream / "AGENT.md").read_text()


def test_generated_patch_refuses_on_wrong_starting_version(cradle_fixture, tmp_path) -> None:
    out = cpr.generate("v1.1.1", "v1.1.2", tmp_path / "patch.py")
    downstream = _make_downstream(tmp_path, "downstream", cradle_version="v1.0.0")

    result = subprocess.run(
        [sys.executable, str(out)], cwd=downstream, capture_output=True, text=True
    )

    assert result.returncode == 2
    assert "Refusing to apply" in result.stderr
    assert "cradle_version: v1.0.0" in (downstream / "AGENT.md").read_text()  # untouched


def test_generate_refuses_when_diff_touches_a_project_owned_path(tmp_path) -> None:
    repo = tmp_path / "bad-fixture"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t.com")
    _git(repo, "config", "user.name", "T")
    (repo / "AGENT.md").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "v1")
    _git(repo, "tag", "v1.0.0")
    (repo / "AGENT.md").write_text("y\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "v2")
    _git(repo, "tag", "v1.0.1")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(cpr, "ROOT", repo)
        with pytest.raises(cpr.PatchScopeError, match="AGENT.md"):
            cpr.generate("v1.0.0", "v1.0.1", tmp_path / "out.py")
    assert not (tmp_path / "out.py").exists()


def _stamped_repo(tmp_path: Path, second_body: str) -> Path:
    """A Cradle stand-in whose release bumps AGENT.md's stamp, with ``second_body``
    as the rest of AGENT.md at the second tag, beside one real fix."""
    repo = tmp_path / "stamped"
    (repo / "backend/scripts").mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t.com")
    _git(repo, "config", "user.name", "T")
    (repo / "AGENT.md").write_text("---\ncradle_version: v1.1.1   # stamp\n---\nbody\n", encoding="utf-8")
    (repo / "backend/scripts/tool.py").write_text("old infra content\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "v1.1.1")
    _git(repo, "tag", "v1.1.1")
    (repo / "AGENT.md").write_text(
        f"---\ncradle_version: v1.1.2   # stamp\n---\n{second_body}", encoding="utf-8")
    (repo / "backend/scripts/tool.py").write_text("new infra content, fixed a bug\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "v1.1.2")
    _git(repo, "tag", "v1.1.2")
    return repo


def test_a_release_that_only_bumps_agent_md_stamp_is_still_a_patch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cpr, "ROOT", _stamped_repo(tmp_path, "body\n"))

    out = cpr.generate("v1.1.1", "v1.1.2", tmp_path / "patch.py")

    assert "'AGENT.md'" not in out.read_text(encoding="utf-8")  # never shipped
    downstream = _make_downstream(tmp_path, "downstream")
    (downstream / "AGENT.md").write_text(
        "---\ncradle_version: v1.1.1\nbrd_status: locked\n---\nThe project's own BRD.\n",
        encoding="utf-8")
    result = subprocess.run([sys.executable, str(out)], cwd=downstream,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    agent_md = (downstream / "AGENT.md").read_text()
    assert "cradle_version: v1.1.2" in agent_md
    assert "The project's own BRD." in agent_md and "brd_status: locked" in agent_md
    assert (downstream / "backend/scripts/tool.py").read_text() == "new infra content, fixed a bug\n"


def test_any_other_agent_md_change_beside_the_stamp_still_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cpr, "ROOT", _stamped_repo(tmp_path, "body, and a new section\n"))

    with pytest.raises(cpr.PatchScopeError, match="AGENT.md"):
        cpr.generate("v1.1.1", "v1.1.2", tmp_path / "patch.py")


def test_generate_raises_when_tags_are_identical(cradle_fixture, tmp_path) -> None:
    with pytest.raises(cpr.PatchScopeError, match="No differences"):
        cpr.generate("v1.1.1", "v1.1.1", tmp_path / "out.py")


def test_main_returns_1_and_prints_usage_with_too_few_args() -> None:
    assert cpr.main(["only-one-tag"]) == 1
