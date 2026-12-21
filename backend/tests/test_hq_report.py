"""The cradle-side reporter script (DT4, Decision #78 D3/D6).

`backend/scripts/hq_report.py` is the canonical copy of a file that gets dropped
into every Cradle repo. It is stdlib-only and imported here by path rather than
as a package, because that is how it actually runs in the wild.

Ported from `luthen-hq/backend/tests/test_hq_report.py` (the canonical test
suite for this script). Import paths and fixtures are adapted for this repo;
the assertions are unchanged except where noted below.

Two adaptations from the canonical suite:

* The "real archived plans" tests there run against `luthen-hq`'s own,
  production `docs/plans/*.md` history — real files this repo has none of
  yet (`cradle-core` is the pristine template, not a locked, developed
  agent). The edge cases those files exercise (a parenthetical phase title,
  a heading with no phase number, a batch-labelled Major Task heading, and
  a pre-convention heading style that must be rejected) are real and worth
  covering here too, so this suite ports them onto small hand-written
  fixtures under `backend/tests/fixtures/plans/` instead, each labelled with which real-world
  case it stands in for.
* `test_client_and_contract_versions_match_the_server` there imports
  `agent.delivery` to compare against the live server's constants — that
  module lives only in `luthen-hq` (the receiving side), not in a Cradle
  project's own `backend/agent/`. Ported as a check against the published
  wire-contract values instead (`luthen-hq/docs/DT-CONTRACT.md`), which is
  what a Cradle project actually has to stay in sync with.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "backend" / "scripts" / "hq_report.py"


def _load():
    spec = importlib.util.spec_from_file_location("hq_report", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


hq = _load()

MINIMAL_PLAN = """# Demo Agent Development Plan — Phase 3: Widgets

## Major Task 1: First thing

**Goal:** Make the thing exist.
**Status:** 🟢 done

### Sub-tasks
- 1.1 🟢 Wrote the code
- 1.2 🔴 Wrote the docs

### Done when
The thing exists and a smoke test passes.

---

## Major Task 2: Second thing

**Goal:** Make it good.
**Status:** 🟡 in progress

### Sub-tasks
- 2.1 ⚪ Deferred bit
"""


# ── Parsing the shape the template describes ────────────────────────


def test_parses_the_template_shape() -> None:
    out = hq.parse_plan(MINIMAL_PLAN, plan_path="DEVELOPMENT_PLAN.md")
    assert out["plan"] == {
        "plan_path": "DEVELOPMENT_PLAN.md", "number": 3, "title": "Phase 3: Widgets",
    }
    refs = {t["external_ref"]: t for t in out["tasks"]}
    assert set(refs) == {"1", "1.1", "1.2", "2", "2.1"}
    assert refs["1"]["status"] == "done"
    assert refs["1"]["goal"] == "Make the thing exist."
    assert refs["1"]["done_when"].startswith("The thing exists")
    assert refs["1.2"]["status"] == "todo"
    assert refs["2"]["status"] == "in_progress"
    assert refs["2.1"]["status"] == "deferred"


def test_subtask_titles_survive_markdown() -> None:
    out = hq.parse_plan(MINIMAL_PLAN)
    sub = next(t for t in out["tasks"] if t["external_ref"] == "1.1")
    assert sub["title"] == "Wrote the code"


# ── Parsing this repo's real plans ──────────────────────────────────


def _real_plans() -> list[Path]:
    return sorted(p for p in (_REPO / "backend" / "tests" / "fixtures" / "plans").glob("*.md"))


@pytest.mark.parametrize("marker,expected", list(hq.MARKERS.items()))
def test_every_documented_marker_maps(marker, expected) -> None:
    assert hq._marker_to_status(marker, 1, "x") == expected


def test_parses_the_live_development_plan() -> None:
    """A project has DEVELOPMENT_PLAN.md only from its development phase on, and
    Cradle Core never commits one — the template shape is covered above."""
    plan = _REPO / "DEVELOPMENT_PLAN.md"
    if not plan.exists():
        pytest.skip("no DEVELOPMENT_PLAN.md yet — written after the BRD is locked")
    out = hq.parse_plan(plan.read_text(encoding="utf-8"), plan_path="DEVELOPMENT_PLAN.md")
    majors = [t for t in out["tasks"] if "." not in t["external_ref"]]
    assert len(majors) >= 3
    assert all(t["status"] in {"todo", "in_progress", "done", "deferred"} for t in out["tasks"])


def test_parses_archived_plans_with_varied_headings() -> None:
    """Fixtures under `backend/tests/fixtures/plans/` stand in for real headings this script must
    handle (see the module docstring):
        "phase-2.md"                    — a parenthetical phase title
        "phase-7-orgchart.md"           — no phase number in the heading at all
        "phase-7-mobile-responsiveness.md" — a "(A1)" batch-labelled Major Task
        "phase-6.md"                   — pre-"## Major Task N:" heading style,
                                          expected to fail parsing
    """
    parsed, failed = [], []
    for plan in _real_plans():
        try:
            parsed.append((plan.name, hq.parse_plan(plan.read_text(encoding="utf-8"), plan_path=plan.name)))
        except hq.PlanError as exc:
            failed.append((plan.name, str(exc)))

    # Only phase-6.md is expected to fail: it predates the Major Task heading
    # convention and uses "## Phase E0 — ..." headings instead.
    assert [name for name, _ in failed] == ["phase-6.md"], failed
    # Every other fixture parses. Counted rather than hard-coded, so a new
    # fixture needs no change here.
    assert len(parsed) == len(list(_real_plans())) - 1

    by_name = dict(parsed)
    assert by_name["phase-2.md"]["plan"]["number"] == 2
    assert by_name["phase-7-orgchart.md"]["plan"]["number"] is None
    assert by_name["phase-7-orgchart.md"]["plan"]["title"] == "Org chart (§18)"


def test_major_task_batch_labels_are_kept_in_the_title() -> None:
    """"## Major Task 2 (A1): Pre-auth shell" — the parenthetical is how the team
    refers to that task, so it belongs in the title rather than being dropped."""
    plan = _REPO / "backend" / "tests" / "fixtures" / "plans" / "phase-7-mobile-responsiveness.md"
    out = hq.parse_plan(plan.read_text(encoding="utf-8"), plan_path=plan.name)
    titles = [t["title"] for t in out["tasks"] if "." not in t["external_ref"]]
    assert any(title.startswith("(A1)") for title in titles), titles


# ── Rejecting what it should reject ─────────────────────────────────


def test_a_plan_with_no_major_tasks_is_rejected() -> None:
    with pytest.raises(hq.PlanError, match="Major Task"):
        hq.parse_plan("# Some Agent Development Plan — Phase 1\n\nJust prose.\n")


def test_an_unknown_status_marker_is_rejected_with_a_line_number() -> None:
    bad = MINIMAL_PLAN.replace("- 1.1 🟢 Wrote the code", "- 1.1 ❓ Wrote the code")
    with pytest.raises(hq.PlanError) as exc:
        hq.parse_plan(bad)
    assert "line" in str(exc.value)
    assert "sub-task 1.1" in str(exc.value)


def test_mismatched_subtask_numbering_is_rejected() -> None:
    bad = MINIMAL_PLAN.replace("- 1.2 🔴 Wrote the docs", "- 3.2 🔴 Wrote the docs")
    with pytest.raises(hq.PlanError, match="numbering must match"):
        hq.parse_plan(bad)


def test_a_non_plan_file_is_rejected() -> None:
    with pytest.raises(hq.PlanError):
        hq.parse_plan("no heading here at all\n")


# ── Git attribution ─────────────────────────────────────────────────


def _git_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=tmp_path, check=True)
    return tmp_path


def test_attribution_reads_the_claude_md_commit_trailer(tmp_path: Path) -> None:
    """CLAUDE.md mandates "Major task N done per DEVELOPMENT_PLAN.md" on every
    major-task commit, which is what makes per-task attribution exact rather
    than guesswork."""
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "feat: first thing\n\nMajor task 1 done per DEVELOPMENT_PLAN.md"],
        cwd=root, check=True,
    )

    payload = hq.parse_plan(MINIMAL_PLAN)
    hq.apply_attribution(root, payload, "DEVELOPMENT_PLAN.md")
    by_ref = {t["external_ref"]: t for t in payload["tasks"]}
    assert by_ref["1"].get("reporter_email") == "dev@example.com"


def test_only_done_major_tasks_are_attributed(tmp_path: Path) -> None:
    """An in-progress task has no single person who finished it, and sub-tasks
    are too fine-grained to attribute honestly from git history."""
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)

    payload = hq.parse_plan(MINIMAL_PLAN)
    hq.apply_attribution(root, payload, "DEVELOPMENT_PLAN.md")
    by_ref = {t["external_ref"]: t for t in payload["tasks"]}
    assert "reporter_email" in by_ref["1"]            # done
    assert "reporter_email" not in by_ref["2"]        # in progress
    assert "reporter_email" not in by_ref["1.1"]      # sub-task, though done


def test_attribution_never_raises_outside_a_git_repo(tmp_path: Path) -> None:
    payload = hq.parse_plan(MINIMAL_PLAN)
    hq.apply_attribution(tmp_path, payload, "DEVELOPMENT_PLAN.md")  # must not raise


# ── Config + failure posture ────────────────────────────────────────


def test_load_env_reads_a_dotenv_without_clobbering_real_env(tmp_path, monkeypatch) -> None:
    (tmp_path / ".env").write_text(
        'LUTHEN_HQ_URL="https://hq.example.com"\n'
        "# a comment\n"
        "LUTHEN_HQ_KEY=hq_abc\n"
        "ALREADY_SET=from-file\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ALREADY_SET", "from-env")
    monkeypatch.delenv("LUTHEN_HQ_URL", raising=False)
    monkeypatch.delenv("LUTHEN_HQ_KEY", raising=False)

    hq.load_env(tmp_path)
    import os
    assert os.environ["LUTHEN_HQ_URL"] == "https://hq.example.com"
    assert os.environ["LUTHEN_HQ_KEY"] == "hq_abc"
    assert os.environ["ALREADY_SET"] == "from-env"


def test_missing_key_is_a_clean_skip_not_a_failure(tmp_path, monkeypatch, capsys) -> None:
    """Onboarding is opt-in per repo, so this script ships in projects that never
    enable it. An unregistered repo must be a no-op, not a red build."""
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.delenv("LUTHEN_HQ_URL", raising=False)
    monkeypatch.delenv("LUTHEN_HQ_KEY", raising=False)

    assert hq.main([]) == 0
    assert "skipping sync" in capsys.readouterr().out


def test_a_missing_plan_exits_zero_but_nonzero_under_strict(tmp_path, monkeypatch) -> None:
    root = _git_repo(tmp_path)
    monkeypatch.chdir(root)
    assert hq.main([]) == 0
    assert hq.main(["--strict"]) == 1


def test_a_broken_plan_exits_zero_but_nonzero_under_strict(tmp_path, monkeypatch) -> None:
    """A parse failure must never fail a developer's commit — but CI should see it."""
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text("nothing useful here\n", encoding="utf-8")
    monkeypatch.chdir(root)
    assert hq.main([]) == 0
    assert hq.main(["--strict"]) == 1


def test_dry_run_prints_the_payload_and_sends_nothing(tmp_path, monkeypatch, capsys) -> None:
    import json
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")

    def explode(*a, **k):  # any network call is a test failure
        raise AssertionError("--dry-run must not send anything")

    monkeypatch.setattr(hq.urllib.request, "urlopen", explode)
    assert hq.main(["--dry-run"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["contract_version"] == hq.CONTRACT_VERSION
    assert payload["client_version"] == hq.CLIENT_VERSION
    assert payload["plan"]["plan_path"] == "DEVELOPMENT_PLAN.md"


def test_client_and_contract_versions_match_the_server() -> None:
    """The copied script and Luthen HQ must agree on what they ship, or the
    outdated-client warning would fire against a current copy.

    Cradle projects have no `agent.delivery` module (that lives only on
    HQ's receiving side) to import and compare against directly, so this
    checks against the published wire-contract values instead
    (`luthen-hq/docs/DT-CONTRACT.md`, `agent/delivery.py`'s own
    `CONTRACT_VERSION`/`SHIPPED_CLIENT_VERSION`). Bump these two literals
    whenever `CLIENT_VERSION` here is bumped to match a new HQ release."""
    assert hq.CLIENT_VERSION == "1.9.2"
    assert hq.CONTRACT_VERSION == 1


# ── AGENT.md timeline parsing (DT9, Decision #86) ───────────────────
#
# Deliberately different failure posture from parse_plan above: a problem in
# one section (§13 or §14) must warn and omit just that section, never raise,
# and must never affect the other section or the plan+tasks sync alongside it.
# Two of these tests reproduce real bugs found while building this against
# this repo's own AGENT.md — see Decision #86 and the fixed Decision #83 row.

MINIMAL_AGENT_MD = """---
brd_status: locked
---

## 13. Decisions log

| # | Date | Decision | Rationale | Supersedes |
|---|------|----------|-----------|------------|
| 2 | 2026-01-02 | **Second decision** | Because reasons. | extends #1 |
| 1 | 2026-01-01 | **First decision** | The beginning. | — |

## 14. Open questions

| # | Question | Status | Blocking? |
|---|----------|--------|-----------|
| Q1 | Which colour? | 🔴 open | Yes |
| Q2 | Which font? | ✅ resolved | No |
"""


def test_parses_a_clean_decisions_log() -> None:
    decisions = hq.parse_decisions_log(MINIMAL_AGENT_MD)
    assert [d["ref"] for d in decisions] == ["2", "1"]
    assert decisions[0]["title"] == "Second decision"
    assert decisions[0]["rationale"] == "Because reasons."
    assert decisions[0]["supersedes"] == "extends #1"
    assert decisions[1]["supersedes"] is None  # "—" normalises to None


def test_parses_clean_open_questions() -> None:
    questions = hq.parse_open_questions(MINIMAL_AGENT_MD)
    assert [q["ref"] for q in questions] == ["Q1", "Q2"]
    assert questions[0]["blocking"] is True
    assert questions[1]["blocking"] is False


def test_missing_heading_returns_none() -> None:
    plain = "# Just a doc\n\nNothing relevant here.\n"
    assert hq.parse_decisions_log(plain) is None
    assert hq.parse_open_questions(plain) is None


def test_a_malformed_row_omits_the_whole_section_not_just_that_row() -> None:
    """A row missing its Supersedes cell — the real bug this repo's own
    AGENT.md had in Decision #83's row before it was fixed. A partial read of
    an append-only history would be a silent gap, so this is all-or-nothing."""
    bad = MINIMAL_AGENT_MD.replace(
        "| 1 | 2026-01-01 | **First decision** | The beginning. | — |",
        "| 1 | 2026-01-01 | **First decision** | The beginning. |",
    )
    assert hq.parse_decisions_log(bad) is None
    # The two sections fail independently — a broken §13 must not cost a
    # working §14.
    assert hq.parse_open_questions(bad) is not None


def test_a_pipe_inside_inline_code_is_not_a_cell_delimiter() -> None:
    """The real Decision #68 bug: a route-alternation string with unescaped
    pipes inside backticks. GFM still requires escaping there, but it is a
    near-universal blind spot for anyone hand-writing these tables."""
    text = MINIMAL_AGENT_MD.replace(
        "| 1 | 2026-01-01 | **First decision** | The beginning. | — |",
        "| 1 | 2026-01-01 | **First decision** | See `/leave?tab=overview|apply|history` for the route. | — |",
    )
    decisions = hq.parse_decisions_log(text)
    assert decisions is not None
    first = next(d for d in decisions if d["ref"] == "1")
    assert first["rationale"] == "See `/leave?tab=overview|apply|history` for the route."


def test_an_escaped_pipe_is_unescaped_in_the_cell() -> None:
    text = (
        "## 13. Decisions log\n\n"
        "| # | Date | Decision | Rationale | Supersedes |\n"
        "|---|------|----------|-----------|------------|\n"
        "| 1 | 2026-01-01 | **A decision** | 'cradle' \\| 'normal' | — |\n"
    )
    decisions = hq.parse_decisions_log(text)
    assert decisions is not None
    assert decisions[0]["rationale"] == "'cradle' | 'normal'"


def test_a_heading_with_no_data_rows_yields_an_empty_list_not_none() -> None:
    """Found the heading, header row, and separator row all parsed cleanly —
    zero decisions is a legitimate (if unusual) state, not a parse failure."""
    text = (
        "## 13. Decisions log\n\n"
        "| # | Date | Decision | Rationale | Supersedes |\n"
        "|---|------|----------|-----------|------------|\n"
        "\n## 14. Open questions\n"
    )
    assert hq.parse_decisions_log(text) == []


def test_attach_timeline_with_no_agent_md_is_a_silent_skip(tmp_path) -> None:
    payload: dict = {}
    warnings = hq.attach_timeline(tmp_path, payload)
    assert warnings == []
    assert "decisions" not in payload
    assert "open_questions" not in payload


def test_attach_timeline_attaches_both_sections_when_clean(tmp_path) -> None:
    (tmp_path / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    payload: dict = {}
    warnings = hq.attach_timeline(tmp_path, payload)
    assert warnings == []
    assert [d["ref"] for d in payload["decisions"]] == ["2", "1"]
    assert [q["ref"] for q in payload["open_questions"]] == ["Q1", "Q2"]


def test_attach_timeline_warns_and_omits_just_the_broken_section(tmp_path) -> None:
    bad = MINIMAL_AGENT_MD.replace(
        "| 1 | 2026-01-01 | **First decision** | The beginning. | — |",
        "| 1 | 2026-01-01 | **First decision** | The beginning. |",
    )
    (tmp_path / "AGENT.md").write_text(bad, encoding="utf-8")
    payload: dict = {}
    warnings = hq.attach_timeline(tmp_path, payload)
    assert "decisions" not in payload
    assert "open_questions" in payload
    assert any("13" in w for w in warnings)


def test_dry_run_includes_timeline_when_agent_md_exists(tmp_path, monkeypatch, capsys) -> None:
    import json
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    (root / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")

    def explode(*a, **k):  # any network call is a test failure
        raise AssertionError("--dry-run must not send anything")

    monkeypatch.setattr(hq.urllib.request, "urlopen", explode)
    assert hq.main(["--dry-run"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert [d["ref"] for d in payload["decisions"]] == ["2", "1"]
    assert [q["ref"] for q in payload["open_questions"]] == ["Q1", "Q2"]


def test_dry_run_prints_timeline_warnings_to_stderr_not_stdout(tmp_path, monkeypatch, capsys) -> None:
    """stdout must stay pure JSON even when a timeline section is broken —
    warnings ride stderr, the same channel HQ's own response warnings use."""
    import json
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    bad = MINIMAL_AGENT_MD.replace(
        "| 1 | 2026-01-01 | **First decision** | The beginning. | — |",
        "| 1 | 2026-01-01 | **First decision** | The beginning. |",
    )
    (root / "AGENT.md").write_text(bad, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.delenv("LUTHEN_HQ_URL", raising=False)
    monkeypatch.delenv("LUTHEN_HQ_KEY", raising=False)

    assert hq.main(["--dry-run"]) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert "decisions" not in payload
    assert "open_questions" in payload
    assert "warning" in captured.err


# ── Timeline-only sync: no plan file at all (Decision #108) ─────────
#
# The plan+tasks sync and the AGENT.md timeline sync are independent — a
# project with no current DEVELOPMENT_PLAN.md (between phases, or one that
# hasn't started task-tracking yet) must still sync its §13/§14 timeline
# rather than the whole script bailing out before ever looking at AGENT.md.


def test_build_timeline_only_payload_returns_none_without_agent_md(tmp_path) -> None:
    assert hq.build_timeline_only_payload(tmp_path) is None


def test_build_timeline_only_payload_returns_none_when_no_section_parses(tmp_path) -> None:
    (tmp_path / "AGENT.md").write_text("---\nbrd_status: locked\n---\nJust prose.\n", encoding="utf-8")
    assert hq.build_timeline_only_payload(tmp_path) is None


def test_build_timeline_only_payload_carries_decisions_and_open_questions(tmp_path) -> None:
    (tmp_path / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    result = hq.build_timeline_only_payload(tmp_path)
    assert result is not None
    payload, warnings = result
    assert warnings == []
    assert payload["contract_version"] == hq.CONTRACT_VERSION
    assert payload["client_version"] == hq.CLIENT_VERSION
    assert "plan" not in payload
    assert "tasks" not in payload
    assert [d["ref"] for d in payload["decisions"]] == ["2", "1"]
    assert [q["ref"] for q in payload["open_questions"]] == ["Q1", "Q2"]


def test_missing_plan_with_no_agent_md_still_falls_back_to_the_original_failure(tmp_path, monkeypatch) -> None:
    """No plan and no AGENT.md means genuinely nothing to report — unchanged
    from the pre-#108 behaviour."""
    root = _git_repo(tmp_path)
    monkeypatch.chdir(root)
    assert hq.main([]) == 0
    assert hq.main(["--strict"]) == 1


def test_missing_plan_with_agent_md_dry_runs_a_timeline_only_payload(tmp_path, monkeypatch, capsys) -> None:
    import json
    root = _git_repo(tmp_path)
    (root / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")

    def explode(*a, **k):  # any network call is a test failure
        raise AssertionError("--dry-run must not send anything")

    monkeypatch.setattr(hq.urllib.request, "urlopen", explode)
    assert hq.main(["--dry-run"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert "plan" not in payload
    assert [d["ref"] for d in payload["decisions"]] == ["2", "1"]


def test_missing_plan_with_agent_md_posts_a_timeline_only_payload(tmp_path, monkeypatch, capsys) -> None:
    import json

    root = _git_repo(tmp_path)
    (root / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")

    sent: dict = {}

    class FakeResponse:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self._body

    def fake_urlopen(req, timeout=None):
        # The sync POST carries a JSON body; the poll GET added in Phase 9a
        # MT2 (hq.poll_for_patch) does not — distinguish on that rather than
        # the URL, matching how the two are actually built.
        if req.data is None:
            sent["poll_url"] = req.full_url
            return FakeResponse(json.dumps(
                {"patch_available": False, "latest_cradle_core_version": None, "pending_crs": []}
            ).encode("utf-8"))
        sent["url"] = req.full_url
        assert req.get_header("Content-encoding") == "gzip"
        sent["body"] = json.loads(hq.gzip.decompress(req.data).decode("utf-8"))
        return FakeResponse(json.dumps(
            {"ok": True, "decisions_synced": 2, "open_questions_synced": 2, "warnings": []}
        ).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.main([]) == 0

    assert "plan" not in sent["body"]
    assert "tasks" not in sent["body"]
    assert sent["poll_url"].endswith("/api/sync/delivery/poll")
    out = capsys.readouterr().out
    assert "timeline only" in out


# ── Malformed-but-present plan still syncs the timeline (Decision #139) ──
#
# Before #139, a plan file that failed parse_plan's template check raised
# PlanError straight out of build_payload(), which aborted the whole payload
# *before* attach_timeline() ever ran — so a perfectly valid AGENT.md §13/§14
# never got synced either. These reproduce that exact combination (malformed
# plan present + valid AGENT.md) — the gap the pre-#139 test suite never
# exercised (every prior "timeline survives" test used a *missing* plan file,
# not a *broken* one) — and confirm attach_timeline now runs regardless.


def test_build_payload_with_malformed_plan_sets_plan_error_and_omits_plan_tasks(tmp_path) -> None:
    plan_file = tmp_path / "DEVELOPMENT_PLAN.md"
    plan_file.write_text("nothing useful here\n", encoding="utf-8")
    (tmp_path / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")

    payload, warnings = hq.build_payload(tmp_path, plan_file, plan_path="DEVELOPMENT_PLAN.md")

    assert warnings == []
    assert "plan" not in payload
    assert "tasks" not in payload
    assert payload["plan_error"] is not None
    assert "no '# ...' heading" in payload["plan_error"]
    # The whole point: a broken plan must not cost the timeline its sync.
    assert [d["ref"] for d in payload["decisions"]] == ["2", "1"]
    assert [q["ref"] for q in payload["open_questions"]] == ["Q1", "Q2"]


def test_build_payload_with_a_valid_plan_explicitly_clears_plan_error(tmp_path) -> None:
    """`plan_error` is sent as an explicit `None`, not omitted, on a clean
    parse — see docs/DT-CONTRACT.md §3.2 on why an omitted field means "not
    reported this sync" rather than "clear it": only an explicit `None` can
    tell Luthen HQ to clear a previously-reported error."""
    plan_file = tmp_path / "DEVELOPMENT_PLAN.md"
    plan_file.write_text(MINIMAL_PLAN, encoding="utf-8")

    payload, _ = hq.build_payload(tmp_path, plan_file, plan_path="DEVELOPMENT_PLAN.md")

    assert "plan_error" in payload
    assert payload["plan_error"] is None
    assert payload["plan"]["plan_path"] == "DEVELOPMENT_PLAN.md"


def test_a_broken_plan_with_agent_md_dry_runs_a_partial_payload(tmp_path, monkeypatch, capsys) -> None:
    import json
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text("nothing useful here\n", encoding="utf-8")
    (root / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")

    def explode(*a, **k):  # any network call is a test failure
        raise AssertionError("--dry-run must not send anything")

    monkeypatch.setattr(hq.urllib.request, "urlopen", explode)
    assert hq.main(["--dry-run"]) == 0

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert "plan" not in payload
    assert payload["plan_error"] is not None
    assert [d["ref"] for d in payload["decisions"]] == ["2", "1"]
    assert "does not match the Cradle plan template" in captured.err


def test_a_broken_plan_with_agent_md_posts_a_partial_payload_and_still_fails_strict(
    tmp_path, monkeypatch, capsys
) -> None:
    """The core Decision #139 behaviour: the timeline still reaches HQ even
    though the plan is broken, but --strict still catches the broken plan —
    partial delivery success must never mask a real defect from CI."""
    import json

    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text("nothing useful here\n", encoding="utf-8")
    (root / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")

    sent: dict = {}

    class FakeResponse:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self._body

    def fake_urlopen(req, timeout=None):
        if req.data is None:
            return FakeResponse(json.dumps(
                {"patch_available": False, "latest_cradle_core_version": None, "pending_crs": []}
            ).encode("utf-8"))
        sent["body"] = json.loads(hq.gzip.decompress(req.data).decode("utf-8"))
        return FakeResponse(json.dumps(
            {"ok": True, "decisions_synced": 2, "open_questions_synced": 2, "warnings": []}
        ).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)

    # Non-strict: still exits 0 — reporting is a side-effect, never a gate.
    assert hq.main([]) == 0
    assert "plan" not in sent["body"]
    assert "tasks" not in sent["body"]
    assert sent["body"]["plan_error"] is not None
    assert len(sent["body"]["decisions"]) == 2
    out = capsys.readouterr().out
    assert "is broken" in out
    assert "timeline only" in out

    # Strict (CI): the send still happens, but the exit code must flag the defect.
    sent.clear()
    assert hq.main(["--strict"]) == 1
    assert len(sent["body"]["decisions"]) == 2


# ── Cradle Core version + patch poll (Phase 9a MT2, AGENT.md §19) ──


def test_attach_cradle_core_version_omits_when_neither_set(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("CRADLE_CORE_VERSION", raising=False)
    payload: dict = {}
    hq.attach_cradle_core_version(tmp_path, payload)
    assert "cradle_core_version" not in payload


def test_attach_cradle_core_version_env_var_strips_whitespace(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CRADLE_CORE_VERSION", "  1.4.0  ")
    payload: dict = {}
    hq.attach_cradle_core_version(tmp_path, payload)
    assert payload["cradle_core_version"] == "1.4.0"


def test_attach_cradle_core_version_ignores_blank_env_var(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CRADLE_CORE_VERSION", "   ")
    payload: dict = {}
    hq.attach_cradle_core_version(tmp_path, payload)
    assert "cradle_core_version" not in payload


def test_attach_cradle_core_version_falls_back_to_the_committed_file(tmp_path, monkeypatch) -> None:
    """§14 Q11's resolved answer — a committed .cradle-core-version file,
    read when the env var isn't set."""
    monkeypatch.delenv("CRADLE_CORE_VERSION", raising=False)
    (tmp_path / hq.CRADLE_CORE_VERSION_FILE).write_text("1.5.0\n", encoding="utf-8")
    payload: dict = {}
    hq.attach_cradle_core_version(tmp_path, payload)
    assert payload["cradle_core_version"] == "1.5.0"


def test_attach_cradle_core_version_env_var_takes_precedence_over_the_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("CRADLE_CORE_VERSION", "2.0.0")
    (tmp_path / hq.CRADLE_CORE_VERSION_FILE).write_text("1.5.0\n", encoding="utf-8")
    payload: dict = {}
    hq.attach_cradle_core_version(tmp_path, payload)
    assert payload["cradle_core_version"] == "2.0.0"


def test_dry_run_omits_cradle_core_version_when_unset(tmp_path, monkeypatch, capsys) -> None:
    import json
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")
    monkeypatch.delenv("CRADLE_CORE_VERSION", raising=False)
    assert hq.main(["--dry-run"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert "cradle_core_version" not in payload


def test_dry_run_includes_cradle_core_version_when_set(tmp_path, monkeypatch, capsys) -> None:
    import json
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")
    monkeypatch.setenv("CRADLE_CORE_VERSION", "1.4.0")
    assert hq.main(["--dry-run"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["cradle_core_version"] == "1.4.0"


def test_poll_for_patch_returns_none_on_any_failure(monkeypatch) -> None:
    def explode(req, timeout=None):
        raise OSError("network is down")

    monkeypatch.setattr(hq.urllib.request, "urlopen", explode)
    assert hq.poll_for_patch("https://hq.example.com", "hq_deadbeef1234_secret") is None


def test_poll_for_patch_parses_the_response(monkeypatch) -> None:
    import json

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(
                {"patch_available": True, "latest_cradle_core_version": "2.0.0", "pending_crs": []}
            ).encode("utf-8")

    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        return FakeResponse()

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    result = hq.poll_for_patch("https://hq.example.com", "hq_deadbeef1234_secret")
    assert result == {"patch_available": True, "latest_cradle_core_version": "2.0.0", "pending_crs": []}
    assert captured["url"].endswith("/api/sync/delivery/poll")
    assert captured["method"] == "GET"


def test_main_prints_a_notice_when_a_patch_is_available(tmp_path, monkeypatch, capsys) -> None:
    import json

    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")

    class FakeResponse:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self._body

    def fake_urlopen(req, timeout=None):
        if req.data is None:  # the poll GET
            return FakeResponse(json.dumps(
                {"patch_available": True, "latest_cradle_core_version": "2.0.0", "pending_crs": []}
            ).encode("utf-8"))
        return FakeResponse(json.dumps(
            {"ok": True, "tasks_upserted": 1, "inserted": 1, "updated": 0, "warnings": []}
        ).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.main([]) == 0
    out = capsys.readouterr().out
    assert "2.0.0" in out
    assert "available" in out


def test_a_failing_poll_does_not_affect_the_sync_exit_code(tmp_path, monkeypatch, capsys) -> None:
    """The sync already succeeded by the time the poll runs — a down/erroring
    poll endpoint must never turn a good sync into a failure."""
    import json

    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(
                {"ok": True, "tasks_upserted": 1, "inserted": 1, "updated": 0, "warnings": []}
            ).encode("utf-8")

    def fake_urlopen(req, timeout=None):
        if req.data is None:  # the poll GET — simulate it being down
            raise OSError("poll endpoint unreachable")
        return FakeResponse()

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.main(["--strict"]) == 0


# ── Client Requests register (CR-SYSTEM-ARCHITECTURE.md §6.1) ──────────
#
# The worked example straight from client_requests_workflow.md §4.1 — real
# markers, a bare pre-acceptance Sections cell (CR-004), a dated withdrawn
# state with a Decision ref (CR-005), and the link-definition block that a
# naive `"|" in line` scan would need to ignore (it doesn't start with "|",
# so _extract_table_rows already skips it for free).

CLIENT_REQUESTS_REGISTER = """---
brd_status: locked
---

## Client requests

**Status:** register, not a spec section. Format fixed by Cradle; rows kept by Claude Code.
Markers: 🔴 received / clarifying · 🟡 accepted / partial · 🟢 done · ⚪ deferred · ⚫ rejected / withdrawn / superseded / absorbed.

> **Claude Code:** one row per CR, ascending, never deleted.

| CR | Title | Received | State | Sections | Delivery |
|----|-------|----------|-------|----------|----------|
| [CR-001] | Weekly summary in chat | 2026-09-02 | 🟢 done 2026-09-12 | §5 🟢, §8 🟢 | Phase 2 / Major Task 3 · Decision 12 |
| [CR-002] | Export health records as PDF | 2026-09-18 | 🟢 done 2026-09-23 | §5 🟢, §8 🟢, §10 🟢 | Phase 2 / Major Task 5 · Decision 14 |
| [CR-003] | Larger text option | 2026-09-20 | 🟡 accepted | §8 🟡 | Phase 2 / Major Task 6 · Decision 15 |
| [CR-004] | Share records with family | 2026-09-21 | ⚪ deferred → Phase 3 | §6, §9 | §12 Phase 3 · Decision 16 |
| [CR-005] | Voice notes | 2026-09-10 | ⚫ withdrawn 2026-09-18 → Decision 13 | §5 | — |

[CR-001]: docs/client-requests/CR-001-weekly-summary-in-chat.md
[CR-002]: docs/client-requests/CR-002-export-health-records-pdf.md
[CR-003]: docs/client-requests/CR-003-larger-text-option.md
[CR-004]: docs/client-requests/CR-004-share-records-with-family.md
[CR-005]: docs/client-requests/CR-005-voice-notes.md
"""


def test_parses_the_worked_register_example() -> None:
    rows, warnings = hq.parse_client_requests(CLIENT_REQUESTS_REGISTER)
    assert warnings == []
    assert [r["cr_code"] for r in rows] == ["CR-001", "CR-002", "CR-003", "CR-004", "CR-005"]

    cr1 = rows[0]
    assert cr1["title"] == "Weekly summary in chat"
    assert cr1["marker"] == "🟢"
    assert cr1["state"] == "done"
    assert cr1["state_date"] == "2026-09-12"
    assert cr1["state_ref"] is None
    assert cr1["sections"] == [{"section": 5, "marker": "🟢"}, {"section": 8, "marker": "🟢"}]
    assert cr1["delivery"] == "Phase 2 / Major Task 3 · Decision 12"

    cr4 = rows[3]
    assert cr4["state"] == "deferred"
    assert cr4["state_date"] is None
    assert cr4["state_ref"] == "Phase 3"
    assert cr4["sections"] == [{"section": 6, "marker": None}, {"section": 9, "marker": None}]

    cr5 = rows[4]
    assert cr5["state"] == "withdrawn"
    assert cr5["state_date"] == "2026-09-18"
    assert cr5["state_ref"] == "Decision 13"
    assert cr5["delivery"] == "—"


def test_client_requests_heading_absent_returns_none() -> None:
    rows, warnings = hq.parse_client_requests("# Just a doc\n\nNothing relevant here.\n")
    assert rows is None
    assert warnings == []


def test_client_requests_heading_with_no_rows_yields_empty_list() -> None:
    text = "## Client requests\n\n| CR | Title | Received | State | Sections | Delivery |\n|----|---|---|---|---|---|\n"
    rows, warnings = hq.parse_client_requests(text)
    assert rows == []
    assert warnings == []


def test_client_requests_wrong_cell_count_warns_and_skips_only_that_row() -> None:
    """Row-level lenient, unlike §13/§14's all-or-nothing: one bad row must
    not cost every other well-formed row its sync."""
    bad = CLIENT_REQUESTS_REGISTER.replace(
        "| [CR-003] | Larger text option | 2026-09-20 | 🟡 accepted | §8 🟡 | Phase 2 / Major Task 6 · Decision 15 |",
        "| [CR-003] | Larger text option | 2026-09-20 | 🟡 accepted | §8 🟡 |",
    )
    rows, warnings = hq.parse_client_requests(bad)
    assert len(warnings) == 1
    assert warnings[0].startswith("client requests row error:")
    assert [r["cr_code"] for r in rows] == ["CR-001", "CR-002", "CR-004", "CR-005"]


def test_client_requests_malformed_cr_cell_warns_and_skips() -> None:
    bad = CLIENT_REQUESTS_REGISTER.replace("| [CR-003] |", "| CR-003 |")
    rows, warnings = hq.parse_client_requests(bad)
    assert any("malformed CR cell" in w for w in warnings)
    assert "CR-003" not in [r["cr_code"] for r in rows]
    assert len(rows) == 4


def test_client_requests_malformed_state_cell_warns_and_skips() -> None:
    bad = CLIENT_REQUESTS_REGISTER.replace("🟡 accepted", "sideways")
    rows, warnings = hq.parse_client_requests(bad)
    assert any("malformed State cell" in w for w in warnings)
    assert "CR-003" not in [r["cr_code"] for r in rows]


def test_client_requests_malformed_sections_cell_warns_and_skips() -> None:
    bad = CLIENT_REQUESTS_REGISTER.replace("§8 🟡", "eight")
    rows, warnings = hq.parse_client_requests(bad)
    assert any("malformed Sections cell" in w for w in warnings)
    assert "CR-003" not in [r["cr_code"] for r in rows]


def test_attach_client_requests_with_no_agent_md_is_a_silent_skip(tmp_path) -> None:
    payload: dict = {}
    warnings = hq.attach_client_requests(tmp_path, payload)
    assert warnings == []
    assert "client_requests" not in payload


def test_attach_client_requests_attaches_when_clean(tmp_path) -> None:
    (tmp_path / "AGENT.md").write_text(CLIENT_REQUESTS_REGISTER, encoding="utf-8")
    payload: dict = {}
    warnings = hq.attach_client_requests(tmp_path, payload)
    assert warnings == []
    assert [r["cr_code"] for r in payload["client_requests"]] == [
        "CR-001", "CR-002", "CR-003", "CR-004", "CR-005",
    ]


def test_local_cr_register_state_maps_code_to_state_word(tmp_path) -> None:
    (tmp_path / "AGENT.md").write_text(CLIENT_REQUESTS_REGISTER, encoding="utf-8")
    assert hq.local_cr_register_state(tmp_path) == {
        "CR-001": "done", "CR-002": "done", "CR-003": "accepted",
        "CR-004": "deferred", "CR-005": "withdrawn",
    }


def test_dry_run_includes_the_register(tmp_path, monkeypatch, capsys) -> None:
    root = _git_repo(tmp_path)
    (root / "AGENT.md").write_text(CLIENT_REQUESTS_REGISTER, encoding="utf-8")
    monkeypatch.chdir(root)
    assert hq.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "CR-001" in out
    assert "client_requests" in out


def test_a_malformed_cr_row_is_a_warning_by_default_but_fails_under_strict(
    tmp_path, monkeypatch, capsys
) -> None:
    root = _git_repo(tmp_path)
    bad = CLIENT_REQUESTS_REGISTER.replace("§8 🟡", "eight")
    (root / "AGENT.md").write_text(bad, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.delenv("LUTHEN_HQ_URL", raising=False)
    monkeypatch.delenv("LUTHEN_HQ_KEY", raising=False)

    assert hq.main(["--dry-run"]) == 0
    err = capsys.readouterr().err
    assert "malformed Sections cell" in err

    assert hq.main(["--dry-run", "--strict"]) == 1


def test_poll_printing_for_pending_crs(tmp_path, monkeypatch, capsys) -> None:
    import json

    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_URL", "https://hq.example.com")
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")

    class FakeResponse:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self._body

    def fake_urlopen(req, timeout=None):
        if req.data is None:
            return FakeResponse(json.dumps({
                "patch_available": False, "latest_cradle_core_version": None,
                "pending_crs": [
                    {"cr_code": "CR-007", "title": "SMS reminders", "revision": 1,
                     "filename": "CR-007-sms-reminders.md", "sha256": "x", "reason": "new"},
                    {"cr_code": "CR-002", "title": "PDF export", "revision": 2,
                     "filename": "CR-002-pdf-export.md", "sha256": "y", "reason": "revision"},
                    {"cr_code": "CR-004", "title": "Voice notes", "revision": 1,
                     "filename": "CR-004-voice-notes.md", "sha256": "z", "reason": "withdraw_requested"},
                ],
            }).encode("utf-8"))
        return FakeResponse(json.dumps(
            {"ok": True, "tasks_upserted": 1, "inserted": 1, "updated": 0, "warnings": []}
        ).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.main([]) == 0
    out = capsys.readouterr().out
    assert 'CR-007 "SMS reminders" waiting (new, rev 1). Run: make cr-pull' in out
    assert "CR-002 revision 2 available. Run: make cr-pull" in out
    assert 'CR-004 withdrawal requested by client. Tell Claude Code: "CR-004 withdrawn"' in out


# ── --pull-crs (section 6.3) ──────────────────────────────────────────


class _FakeCrResponse:
    def __init__(self, body: bytes, headers: dict | None = None) -> None:
        self._body = body
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._body


def test_pull_crs_writes_a_new_file_and_acks(tmp_path, monkeypatch) -> None:
    import hashlib
    import json

    body = b"---\ncr_format: 1\n---\n\n# CR-007\n"
    sha = hashlib.sha256(body).hexdigest()
    acked = {}

    def fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/poll"):
            return _FakeCrResponse(json.dumps({
                "patch_available": False, "latest_cradle_core_version": None,
                "pending_crs": [{
                    "cr_code": "CR-007", "title": "SMS reminders", "revision": 1,
                    "filename": "CR-007-sms-reminders.md", "sha256": sha, "reason": "new",
                }],
            }).encode("utf-8"))
        if req.full_url.endswith("/ack"):
            acked["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeCrResponse(b'{"ok": true}')
        return _FakeCrResponse(body, headers={"X-CR-Revision": "1", "X-CR-SHA256": sha})

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    exit_code = hq.pull_crs(tmp_path, "https://hq.example.com", "hq_deadbeef1234_secret")

    assert exit_code == 0
    written = tmp_path / "docs" / "client-requests" / "CR-007-sms-reminders.md"
    assert written.read_bytes() == body
    assert acked["body"] == {"revision": 1, "sha256": sha}


def test_pull_crs_same_content_new_just_acks(tmp_path, monkeypatch) -> None:
    import hashlib
    import json

    body = b"unchanged content\n"
    sha = hashlib.sha256(body).hexdigest()
    target_dir = tmp_path / "docs" / "client-requests"
    target_dir.mkdir(parents=True)
    (target_dir / "CR-007-sms-reminders.md").write_bytes(body)
    acked = {}

    def fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/poll"):
            return _FakeCrResponse(json.dumps({
                "pending_crs": [{
                    "cr_code": "CR-007", "title": "X", "revision": 1,
                    "filename": "CR-007-sms-reminders.md", "sha256": sha, "reason": "new",
                }],
            }).encode("utf-8"))
        if req.full_url.endswith("/ack"):
            acked["called"] = True
            return _FakeCrResponse(b'{"ok": true}')
        return _FakeCrResponse(body, headers={"X-CR-Revision": "1", "X-CR-SHA256": sha})

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.pull_crs(tmp_path, "https://hq.example.com", "hq_deadbeef1234_secret") == 0
    assert acked.get("called") is True


def test_pull_crs_refuses_a_conflicting_new_file(tmp_path, monkeypatch) -> None:
    import hashlib
    import json

    remote_body = b"remote content\n"
    sha = hashlib.sha256(remote_body).hexdigest()
    target_dir = tmp_path / "docs" / "client-requests"
    target_dir.mkdir(parents=True)
    (target_dir / "CR-007-sms-reminders.md").write_bytes(b"different local content\n")

    def fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/poll"):
            return _FakeCrResponse(json.dumps({
                "pending_crs": [{
                    "cr_code": "CR-007", "title": "X", "revision": 1,
                    "filename": "CR-007-sms-reminders.md", "sha256": sha, "reason": "new",
                }],
            }).encode("utf-8"))
        return _FakeCrResponse(remote_body, headers={"X-CR-Revision": "1", "X-CR-SHA256": sha})

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.pull_crs(tmp_path, "https://hq.example.com", "hq_deadbeef1234_secret") == 1
    assert (target_dir / "CR-007-sms-reminders.md").read_bytes() == b"different local content\n"


def test_pull_crs_refuses_a_revision_past_clarifying(tmp_path, monkeypatch) -> None:
    """Section 6.3 step 5 -- once the local register shows a state other than
    received/clarifying, a revision pull is refused, never overwritten."""
    import json

    # CR-003 is already "🟡 accepted" in the register -- past clarification.
    (tmp_path / "AGENT.md").write_text(CLIENT_REQUESTS_REGISTER, encoding="utf-8")
    fetched = {"called": False}

    def fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/poll"):
            return _FakeCrResponse(json.dumps({
                "pending_crs": [{
                    "cr_code": "CR-003", "title": "Larger text option", "revision": 2,
                    "filename": "CR-003-larger-text-option.md", "sha256": "x", "reason": "revision",
                }],
            }).encode("utf-8"))
        fetched["called"] = True
        return _FakeCrResponse(b"should never be fetched")

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.pull_crs(tmp_path, "https://hq.example.com", "hq_deadbeef1234_secret") == 0
    assert fetched["called"] is False
    assert not (tmp_path / "docs" / "client-requests" / "CR-003-larger-text-option.md").exists()


def test_pull_crs_allows_a_revision_while_clarifying(tmp_path, monkeypatch) -> None:
    import hashlib
    import json

    (tmp_path / "AGENT.md").write_text(
        CLIENT_REQUESTS_REGISTER.replace("🟡 accepted", "🔴 clarifying"), encoding="utf-8"
    )
    body = b"revision 2 content\n"
    sha = hashlib.sha256(body).hexdigest()

    def fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/poll"):
            return _FakeCrResponse(json.dumps({
                "pending_crs": [{
                    "cr_code": "CR-003", "title": "Larger text option", "revision": 2,
                    "filename": "CR-003-larger-text-option.md", "sha256": sha, "reason": "revision",
                }],
            }).encode("utf-8"))
        if req.full_url.endswith("/ack"):
            return _FakeCrResponse(b'{"ok": true}')
        return _FakeCrResponse(body, headers={"X-CR-Revision": "2", "X-CR-SHA256": sha})

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.pull_crs(tmp_path, "https://hq.example.com", "hq_deadbeef1234_secret") == 0
    written = tmp_path / "docs" / "client-requests" / "CR-003-larger-text-option.md"
    assert written.read_bytes() == body


def test_pull_crs_withdraw_requested_only_prints_never_touches_files(tmp_path, monkeypatch, capsys) -> None:
    import json

    def fake_urlopen(req, timeout=None):
        return _FakeCrResponse(json.dumps({
            "pending_crs": [{
                "cr_code": "CR-004", "title": "X", "revision": 1,
                "filename": "CR-004-x.md", "sha256": "z", "reason": "withdraw_requested",
            }],
        }).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.pull_crs(tmp_path, "https://hq.example.com", "hq_deadbeef1234_secret") == 0
    out = capsys.readouterr().out
    assert 'CR-004 withdrawal requested by client. Tell Claude Code: "CR-004 withdrawn"' in out
    assert not (tmp_path / "docs" / "client-requests").exists()


def test_pull_crs_refuses_an_unsafe_filename(tmp_path, monkeypatch) -> None:
    import json

    def fake_urlopen(req, timeout=None):
        return _FakeCrResponse(json.dumps({
            "pending_crs": [{
                "cr_code": "CR-007", "title": "X", "revision": 1,
                "filename": "../../etc/passwd", "sha256": "x", "reason": "new",
            }],
        }).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.pull_crs(tmp_path, "https://hq.example.com", "hq_deadbeef1234_secret") == 1
    assert not (tmp_path / "docs" / "client-requests").exists()


def test_pull_crs_never_runs_git(tmp_path, monkeypatch) -> None:
    import hashlib
    import json

    calls: list = []
    monkeypatch.setattr(hq.subprocess, "run", lambda *a, **kw: calls.append((a, kw)) or hq.subprocess.CompletedProcess(a, 0))

    body = b"content\n"
    sha = hashlib.sha256(body).hexdigest()

    def fake_urlopen(req, timeout=None):
        if req.full_url.endswith("/poll"):
            return _FakeCrResponse(json.dumps({
                "pending_crs": [{
                    "cr_code": "CR-007", "title": "X", "revision": 1,
                    "filename": "CR-007-x.md", "sha256": sha, "reason": "new",
                }],
            }).encode("utf-8"))
        if req.full_url.endswith("/ack"):
            return _FakeCrResponse(b'{"ok": true}')
        return _FakeCrResponse(body, headers={"X-CR-Revision": "1", "X-CR-SHA256": sha})

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    hq.pull_crs(tmp_path, "https://hq.example.com", "hq_deadbeef1234_secret")
    assert calls == []


def test_pull_crs_with_only_cr_filters_to_that_one(tmp_path, monkeypatch, capsys) -> None:
    import json

    def fake_urlopen(req, timeout=None):
        return _FakeCrResponse(json.dumps({
            "pending_crs": [{
                "cr_code": "CR-007", "title": "X", "revision": 1,
                "filename": "CR-007-x.md", "sha256": "z", "reason": "withdraw_requested",
            }],
        }).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.pull_crs(tmp_path, "https://hq.example.com", "hq_deadbeef1234_secret", only_cr="CR-999") == 0
    out = capsys.readouterr().out
    assert "CR-999 is not pending" in out


# ── Decisions source: DECISIONS.md vs inline §13 (cradle-core v1.9.0) ──
#
# v1.9.0 moved the decisions log out of AGENT.md §13 into
# docs/decisions/DECISIONS.md, leaving a pointer stub. Before this, the stub
# parsed as "zero decisions" and HQ's replace_project_timeline wiped the
# project's timeline. "Unknown" must be None (omit the field), never [].

_FIXTURES = Path(__file__).resolve().parent / "fixtures"

STUB_AGENT_MD = """---
brd_status: locked
---

## 13. Decisions log

The decisions log lives in [`docs/decisions/DECISIONS.md`](docs/decisions/DECISIONS.md).
Append new entries there.

## 14. Open questions

| # | Question | Status | Blocking? |
|---|----------|--------|-----------|
| Q1 | Which colour? | 🔴 open | Yes |
"""

DECISIONS_MD = """# Decisions log

> Referenced from `AGENT.md §13`.

| # | Date | Decision | Rationale | Supersedes |
|---|------|----------|-----------|------------|
| 2 | 2026-02-02 | **Second** | Because. | extends #1 |
| 1 | 2026-02-01 | **First** | Start. | — |

---

Trailing prose that is not part of the table.
"""


def _write_decisions_md(root: Path, text: str) -> None:
    path = root / "docs" / "decisions" / "DECISIONS.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_parse_decisions_md_reads_the_cradle_core_fixture_shape() -> None:
    text = (_FIXTURES / "decisions_md_template.md").read_text(encoding="utf-8")
    decisions = hq.parse_decisions_md(text)
    assert decisions == [{
        "ref": "1", "entry_date": "TBD", "title": "Initialized via Cradle wizard",
        "rationale": "First entry", "supersedes": None,
    }]


def test_parse_decisions_md_stops_at_the_first_non_table_line() -> None:
    decisions = hq.parse_decisions_md(DECISIONS_MD)
    assert [d["ref"] for d in decisions] == ["2", "1"]
    assert decisions[0]["title"] == "Second"
    assert decisions[0]["supersedes"] == "extends #1"


def test_parse_decisions_md_with_header_only_is_empty_not_none() -> None:
    text = (
        "# Decisions log\n\n"
        "| # | Date | Decision | Rationale | Supersedes |\n"
        "|---|------|----------|-----------|------------|\n"
    )
    assert hq.parse_decisions_md(text) == []


def test_parse_decisions_md_without_a_table_is_none() -> None:
    assert hq.parse_decisions_md("# Decisions log\n\nNothing yet.\n") is None


def test_parse_decisions_md_with_a_malformed_row_is_none() -> None:
    bad = DECISIONS_MD.replace(
        "| 1 | 2026-02-01 | **First** | Start. | — |", "| 1 | 2026-02-01 | **First** | Start. |"
    )
    assert hq.parse_decisions_md(bad) is None


def test_the_pointer_stub_is_none_not_an_empty_list() -> None:
    """The heart of the timeline-wipe bug: a stub §13 has a heading and no table."""
    assert hq.parse_decisions_log(STUB_AGENT_MD) is None


def test_attach_timeline_prefers_decisions_md_over_the_agent_md_stub(tmp_path) -> None:
    (tmp_path / "AGENT.md").write_text(STUB_AGENT_MD, encoding="utf-8")
    _write_decisions_md(tmp_path, DECISIONS_MD)
    payload: dict = {}
    warnings = hq.attach_timeline(tmp_path, payload)
    assert warnings == []
    assert [d["ref"] for d in payload["decisions"]] == ["2", "1"]
    assert [q["ref"] for q in payload["open_questions"]] == ["Q1"]


def test_attach_timeline_prefers_decisions_md_even_over_an_inline_table(tmp_path) -> None:
    (tmp_path / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    _write_decisions_md(tmp_path, DECISIONS_MD)
    payload: dict = {}
    hq.attach_timeline(tmp_path, payload)
    assert [d["title"] for d in payload["decisions"]] == ["Second", "First"]


def test_attach_timeline_still_reads_the_inline_table_without_decisions_md(tmp_path) -> None:
    """Regression: luthen-hq and luthen-analyst keep §13 inline."""
    (tmp_path / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    payload: dict = {}
    warnings = hq.attach_timeline(tmp_path, payload)
    assert warnings == []
    assert [d["title"] for d in payload["decisions"]] == ["Second decision", "First decision"]


def test_attach_timeline_stub_without_decisions_md_omits_decisions_and_warns(tmp_path) -> None:
    (tmp_path / "AGENT.md").write_text(STUB_AGENT_MD, encoding="utf-8")
    payload: dict = {}
    warnings = hq.attach_timeline(tmp_path, payload)
    assert "decisions" not in payload  # never [] — that would wipe HQ's timeline
    assert "open_questions" in payload
    assert len(warnings) == 1
    assert "AGENT.md" in warnings[0] and "docs/decisions/DECISIONS.md" in warnings[0]


def test_attach_timeline_malformed_decisions_md_omits_decisions_and_names_the_file(tmp_path) -> None:
    (tmp_path / "AGENT.md").write_text(MINIMAL_AGENT_MD, encoding="utf-8")
    _write_decisions_md(tmp_path, "# Decisions log\n\nno table\n")
    payload: dict = {}
    warnings = hq.attach_timeline(tmp_path, payload)
    assert "decisions" not in payload
    assert "open_questions" in payload
    assert any("docs/decisions/DECISIONS.md" in w for w in warnings)


def test_attach_timeline_reads_decisions_md_without_an_agent_md(tmp_path) -> None:
    _write_decisions_md(tmp_path, DECISIONS_MD)
    payload: dict = {}
    warnings = hq.attach_timeline(tmp_path, payload)
    assert warnings == []
    assert [d["ref"] for d in payload["decisions"]] == ["2", "1"]
    assert "open_questions" not in payload


# ── Default URL + --update ──────────────────────────────────────────


class _Resp:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._body


def _serve(monkeypatch, *, source: str | None, version: str = "9.9.9") -> None:
    import json

    def fake_urlopen(req, timeout=None):
        return _Resp(json.dumps({"client_version": version, "source": source}).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)


def _http_error(code: int):
    import io
    return hq.urllib.error.HTTPError(
        "https://hq.example.com/api/sync/client", code, "boom", {}, io.BytesIO(b"")  # type: ignore[arg-type]
    )


LOCAL_SCRIPT = 'CLIENT_VERSION = "1.8.0"\nprint("local")\n'


def test_default_hq_url_is_the_real_one() -> None:
    assert hq.DEFAULT_HQ_URL == "https://hq.luthen.ai"


def test_sync_uses_the_default_url_when_only_the_key_is_set(tmp_path, monkeypatch) -> None:
    import json
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.delenv("LUTHEN_HQ_URL", raising=False)
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")
    seen: list = []

    def fake_urlopen(req, timeout=None):
        seen.append(req.full_url)
        if req.data is None:
            return _Resp(json.dumps({"pending_crs": []}).encode("utf-8"))
        return _Resp(json.dumps({"ok": True, "tasks_upserted": 2}).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    assert hq.main(["--strict"]) == 0
    assert seen and all(u.startswith("https://hq.luthen.ai/") for u in seen)


def test_self_update_identical_source_writes_nothing(tmp_path, monkeypatch) -> None:
    target = tmp_path / "hq_report.py"
    target.write_text(LOCAL_SCRIPT, encoding="utf-8")
    before = target.stat().st_mtime_ns
    _serve(monkeypatch, source=LOCAL_SCRIPT, version=hq.CLIENT_VERSION)
    assert hq.self_update("https://hq.example.com", "k", target) == f"already current ({hq.CLIENT_VERSION})"
    assert target.read_text(encoding="utf-8") == LOCAL_SCRIPT
    assert target.stat().st_mtime_ns == before


def test_self_update_ignores_line_ending_differences(tmp_path, monkeypatch) -> None:
    target = tmp_path / "hq_report.py"
    target.write_bytes(LOCAL_SCRIPT.replace("\n", "\r\n").encode("utf-8"))
    _serve(monkeypatch, source=LOCAL_SCRIPT, version=hq.CLIENT_VERSION)
    assert hq.self_update("https://hq.example.com", "k", target).startswith("already current")


def test_self_update_replaces_a_file_whose_content_differs_at_the_same_version(tmp_path, monkeypatch) -> None:
    target = tmp_path / "hq_report.py"
    target.write_text(LOCAL_SCRIPT, encoding="utf-8")
    new_source = 'CLIENT_VERSION = "1.8.0"\nprint("fixed")\n'
    _serve(monkeypatch, source=new_source, version="1.8.0")
    msg = hq.self_update("https://hq.example.com", "k", target)
    assert msg.startswith("updated")
    assert target.read_text(encoding="utf-8") == new_source
    assert [p.name for p in tmp_path.iterdir()] == ["hq_report.py"]  # no temp file left


def test_self_update_reports_the_version_change(tmp_path, monkeypatch) -> None:
    target = tmp_path / "hq_report.py"
    target.write_text('CLIENT_VERSION = "1.6.0"\n', encoding="utf-8")
    _serve(monkeypatch, source=LOCAL_SCRIPT, version="9.9.0")
    assert hq.self_update("https://hq.example.com", "k", target) == f"updated {hq.CLIENT_VERSION} → 9.9.0"


def test_self_update_preserves_crlf_line_endings(tmp_path, monkeypatch) -> None:
    target = tmp_path / "hq_report.py"
    target.write_bytes(b'CLIENT_VERSION = "1.6.0"\r\nprint("old")\r\n')
    _serve(monkeypatch, source=LOCAL_SCRIPT, version=hq.CLIENT_VERSION)
    hq.self_update("https://hq.example.com", "k", target)
    assert target.read_bytes() == LOCAL_SCRIPT.replace("\n", "\r\n").encode("utf-8")


def test_self_update_keeps_lf_when_the_local_file_is_lf(tmp_path, monkeypatch) -> None:
    target = tmp_path / "hq_report.py"
    target.write_bytes(b'CLIENT_VERSION = "1.6.0"\nprint("old")\n')
    _serve(monkeypatch, source=LOCAL_SCRIPT, version=hq.CLIENT_VERSION)
    hq.self_update("https://hq.example.com", "k", target)
    assert b"\r" not in target.read_bytes()


def test_self_update_rejects_a_body_without_client_version_and_leaves_the_file(tmp_path, monkeypatch) -> None:
    target = tmp_path / "hq_report.py"
    target.write_text(LOCAL_SCRIPT, encoding="utf-8")
    _serve(monkeypatch, source="print('not the reporter')\n")
    with pytest.raises(RuntimeError, match="implausible"):
        hq.self_update("https://hq.example.com", "k", target)
    assert target.read_text(encoding="utf-8") == LOCAL_SCRIPT


def test_self_update_http_error_names_status_and_url_but_not_the_key(tmp_path, monkeypatch) -> None:
    target = tmp_path / "hq_report.py"
    target.write_text(LOCAL_SCRIPT, encoding="utf-8")

    def boom(req, timeout=None):
        raise _http_error(404)

    monkeypatch.setattr(hq.urllib.request, "urlopen", boom)
    with pytest.raises(RuntimeError) as info:
        hq.self_update("https://hq.example.com", "hq_deadbeef1234_secret", target)
    assert "404" in str(info.value)
    assert "https://hq.example.com/api/sync/client" in str(info.value)
    assert "hq_deadbeef1234_secret" not in str(info.value)


def _update_main(tmp_path, monkeypatch, *, key: str | None) -> None:
    root = _git_repo(tmp_path)
    monkeypatch.chdir(root)
    monkeypatch.delenv("LUTHEN_HQ_URL", raising=False)
    if key is None:
        monkeypatch.delenv("LUTHEN_HQ_KEY", raising=False)
    else:
        monkeypatch.setenv("LUTHEN_HQ_KEY", key)


def test_update_http_404_exits_1_without_strict(tmp_path, monkeypatch, capsys) -> None:
    _update_main(tmp_path, monkeypatch, key="hq_deadbeef1234_secret")

    def boom(req, timeout=None):
        raise _http_error(404)

    monkeypatch.setattr(hq.urllib.request, "urlopen", boom)
    assert hq.main(["--update"]) == 1
    err = capsys.readouterr().err
    assert "404" in err and "hq_deadbeef1234_secret" not in err


def test_update_without_a_key_exits_1_without_strict(tmp_path, monkeypatch, capsys) -> None:
    _update_main(tmp_path, monkeypatch, key=None)
    assert hq.main(["--update"]) == 1
    assert "LUTHEN_HQ_KEY" in capsys.readouterr().err


def test_update_success_exits_0(tmp_path, monkeypatch, capsys) -> None:
    _update_main(tmp_path, monkeypatch, key="hq_deadbeef1234_secret")
    source = Path(hq.__file__).read_text(encoding="utf-8")
    _serve(monkeypatch, source=source, version=hq.CLIENT_VERSION)
    assert hq.main(["--update"]) == 0
    assert "already current" in capsys.readouterr().out


# ── B1 (Analyst client view): BRD snapshot + [CR-NNN] task tags ─────────────

BRD_DOC = """---
project: Demo
---

# AGENT.md — Demo

## Status legend
🟢 done

## Table of contents
1. everything

## 1. Identity
We are Demo.

## 5. Capabilities — tools
Users can export PDF.\x20\x20\x20
```
## 9. not a heading, inside a code fence
```

## 6. Memory model
Internal.

## 13. Decisions log
| # | date |

## Client requests
| CR | Title |

## Something unnumbered
Free text.
"""


def test_brd_sections_split_on_top_level_headings_and_skip_legend_and_toc() -> None:
    secs = hq.parse_brd_sections(BRD_DOC)
    assert [s["key"] for s in secs] == ["1", "5", "6", "13", "client-requests", "something-unnumbered"]
    assert secs[0]["heading"] == "1. Identity" and secs[0]["body"] == "We are Demo."
    # A `## ` inside a fenced block stays in its section's body.
    assert "## 9. not a heading" in secs[1]["body"]
    # Trailing whitespace is normalised away so it can't churn the hash.
    assert "export PDF." in secs[1]["body"] and "PDF.   " not in secs[1]["body"]


def test_brd_sections_are_tagged_client_or_internal_by_the_whitelist() -> None:
    audience = {s["key"]: s["audience"] for s in hq.parse_brd_sections(BRD_DOC)}
    assert audience["1"] == "client" and audience["5"] == "client"
    for internal in ("6", "13", "client-requests", "something-unnumbered"):
        assert audience[internal] == "internal"
    assert {"1", "5", "8", "12"} <= hq.CLIENT_VISIBLE_SECTIONS
    assert not ({"6", "7", "13", "14", "15"} & hq.CLIENT_VISIBLE_SECTIONS)


def test_brd_section_hash_moves_only_when_its_own_text_does() -> None:
    a = {s["key"]: s["sha256"] for s in hq.parse_brd_sections(BRD_DOC)}
    b = {
        s["key"]: s["sha256"]
        for s in hq.parse_brd_sections(BRD_DOC.replace("We are Demo.", "We are Demo Ltd."))
    }
    assert a["1"] != b["1"]
    assert all(a[k] == b[k] for k in a if k != "1")
    # CRLF and trailing spaces are not changes.
    c = {s["key"]: s["sha256"] for s in hq.parse_brd_sections(BRD_DOC.replace("\n", "\r\n"))}
    assert a == c


def test_brd_sections_keys_line_up_with_the_cr_register_section_numbers() -> None:
    """A register row's ``§5`` and the snapshot's key ``"5"`` are how HQ finds
    which CR a changed section belongs to."""
    rows, _ = hq.parse_client_requests(
        "## Client requests\n"
        "| CR | Title | Received | State | Sections | Delivery |\n"
        "|----|-------|----------|-------|----------|----------|\n"
        "| [CR-001] | Add export | 2026-09-01 | 🟡 accepted | §5 🟡 | — |\n"
    )
    assert rows is not None
    keys = {s["key"] for s in hq.parse_brd_sections(BRD_DOC)}
    assert {str(s["section"]) for s in rows[0]["sections"]} <= keys


def test_attach_brd_snapshot_carries_sections_and_source(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "AGENT.md").write_text(BRD_DOC, encoding="utf-8")
    monkeypatch.setenv("BITBUCKET_BRANCH", "main")
    monkeypatch.setenv("BITBUCKET_COMMIT", "abc123")
    monkeypatch.setattr(hq, "_git", lambda root, *a: "2026-09-30T10:00:00+00:00" if "show" in a else "")
    payload: dict = {}
    assert hq.attach_brd_snapshot(tmp_path, payload) == []
    snap = payload["brd_snapshot"]
    assert snap["doc"] == "AGENT.md"
    assert snap["source"] == {
        "branch": "main", "commit_sha": "abc123", "committed_at": "2026-09-30T10:00:00+00:00",
    }
    assert [s["key"] for s in snap["sections"]][:2] == ["1", "5"]


def test_attach_brd_snapshot_survives_git_failing(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "AGENT.md").write_text(BRD_DOC, encoding="utf-8")
    monkeypatch.delenv("BITBUCKET_BRANCH", raising=False)
    monkeypatch.delenv("BITBUCKET_COMMIT", raising=False)
    monkeypatch.setattr(hq, "_git", lambda root, *a: "")
    payload: dict = {}
    hq.attach_brd_snapshot(tmp_path, payload)
    assert payload["brd_snapshot"]["source"] == {
        "branch": None, "commit_sha": None, "committed_at": None,
    }


def test_attach_brd_snapshot_is_silent_without_agent_md_or_sections(tmp_path: Path) -> None:
    payload: dict = {}
    assert hq.attach_brd_snapshot(tmp_path, payload) == []
    assert "brd_snapshot" not in payload
    (tmp_path / "AGENT.md").write_text("# nothing here\n", encoding="utf-8")
    assert hq.attach_brd_snapshot(tmp_path, payload) == []
    assert "brd_snapshot" not in payload


def test_an_oversized_snapshot_is_replaced_by_an_error_marker(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "AGENT.md").write_text(BRD_DOC, encoding="utf-8")
    monkeypatch.setattr(hq, "MAX_PAYLOAD_BYTES", 10)
    payload: dict = {}
    warnings = hq.attach_brd_snapshot(tmp_path, payload)
    assert payload["brd_snapshot"] is None and payload["brd_snapshot_error"] == "too_large"
    assert warnings and "too large" in warnings[0]


def test_the_snapshot_cap_counts_the_rest_of_the_payload_uncompressed(tmp_path: Path, monkeypatch) -> None:
    """HQ caps the whole decompressed body, so a snapshot that fits on its own
    but not beside a big decisions timeline must still be dropped (luthen-hq Decision #165:
    luthen-hq's 637 KB snapshot plus 430 KB of decisions was 413'd)."""
    import json
    (tmp_path / "AGENT.md").write_text(BRD_DOC, encoding="utf-8")
    alone: dict = {}
    hq.attach_brd_snapshot(tmp_path, alone)
    monkeypatch.setattr(hq, "MAX_PAYLOAD_BYTES", len(json.dumps(alone).encode("utf-8")) + 100)
    payload: dict = {"decisions": ["x" * 200]}
    hq.attach_brd_snapshot(tmp_path, payload)
    assert payload["brd_snapshot"] is None and payload["brd_snapshot_error"] == "too_large"


def _sync_with_post_codes(tmp_path, monkeypatch, codes: list[int]) -> tuple[int, list[dict]]:
    """Run ``main --strict`` against an HQ whose successive sync POSTs answer
    with ``codes`` (200 = success); returns the exit code and the bodies sent."""
    import json
    root = _git_repo(tmp_path)
    (root / "DEVELOPMENT_PLAN.md").write_text(MINIMAL_PLAN, encoding="utf-8")
    (root / "AGENT.md").write_text("## 1. Identity\nWe are Demo.\n", encoding="utf-8")
    monkeypatch.chdir(root)
    monkeypatch.setenv("LUTHEN_HQ_KEY", "hq_deadbeef1234_secret")
    bodies: list[dict] = []

    def fake_urlopen(req, timeout=None):
        if req.data is None:
            return _Resp(json.dumps({"pending_crs": []}).encode("utf-8"))
        bodies.append(json.loads(hq.gzip.decompress(req.data).decode("utf-8")))
        code = codes[len(bodies) - 1]
        if code != 200:
            raise _http_error(code)
        return _Resp(json.dumps({"ok": True, "tasks_upserted": 2}).encode("utf-8"))

    monkeypatch.setattr(hq.urllib.request, "urlopen", fake_urlopen)
    return hq.main(["--strict"]), bodies


def test_a_413_resends_once_without_the_brd_snapshot(tmp_path, monkeypatch, capsys) -> None:
    """An HQ with a smaller cap (not yet redeployed) still gets the plan."""
    code, bodies = _sync_with_post_codes(tmp_path, monkeypatch, [413, 200])
    assert code == 0
    assert len(bodies) == 2
    assert bodies[0]["brd_snapshot"]["sections"]
    assert bodies[1]["brd_snapshot"] is None and bodies[1]["brd_snapshot_error"] == "too_large"
    assert bodies[1]["tasks"] == bodies[0]["tasks"]
    assert "re-sending without the BRD snapshot" in capsys.readouterr().err


def test_a_second_413_fails_without_looping(tmp_path, monkeypatch) -> None:
    code, bodies = _sync_with_post_codes(tmp_path, monkeypatch, [413, 413])
    assert code == 1
    assert len(bodies) == 2  # the original, then exactly one retry -- no loop


def test_build_payload_includes_the_snapshot_and_the_new_client_version(tmp_path: Path) -> None:
    (tmp_path / "AGENT.md").write_text(BRD_DOC, encoding="utf-8")
    plan = tmp_path / "DEVELOPMENT_PLAN.md"
    plan.write_text(MINIMAL_PLAN, encoding="utf-8")
    payload, _ = hq.build_payload(tmp_path, plan, plan_path="DEVELOPMENT_PLAN.md", attribute=False)
    assert payload["client_version"] == "1.9.2"
    assert payload["brd_snapshot"]["sections"]


def test_timeline_only_payload_carries_the_snapshot_too(tmp_path: Path) -> None:
    (tmp_path / "AGENT.md").write_text("## 1. Identity\nWe are Demo.\n", encoding="utf-8")
    out = hq.build_timeline_only_payload(tmp_path)
    assert out is not None and "brd_snapshot" in out[0]


CR_TAGGED_PLAN = """# Demo Agent Development Plan — Phase 4: Export

## Major Task 1: CSV export [CR-004]

**Goal:** Let users export records. Also covers [CR-007].
**Status:** 🟡 in progress

### Sub-tasks
- 1.1 🟢 Write the exporter [CR-004]
- 1.2 🔴 Add the button

### Done when
Export works; [CR-004] accepted.

---

## Major Task 2: Unrelated

**Goal:** Nothing to do with a request.
**Status:** 🔴 todo

### Done when
Done.
"""


def test_tasks_carry_the_client_requests_they_implement() -> None:
    tasks = {t["external_ref"]: t for t in hq.parse_plan(CR_TAGGED_PLAN)["tasks"]}
    assert tasks["1"]["cr_refs"] == ["CR-004", "CR-007"]
    assert tasks["1.1"]["cr_refs"] == ["CR-004"]
    assert tasks["1.2"]["cr_refs"] == []
    assert tasks["2"]["cr_refs"] == []


HEADING_FORM_PLAN = """# Demo Development Plan — Phase 2

## Major Task 1 (CR-004): Export

**Goal:** Go.
**Status:** 🟡 in progress

### Sub-tasks
- 1.1 🟢 [CR-004] Wrote it
- 1.2 🔴 Docs

---

## Major Task 2 (A1, CR-003): Text size

**Goal:** Bigger.
**Status:** 🔴 todo

---

## Major Task 3: Nothing to do with XCR-009 or CR-12

**Goal:** x
**Status:** 🔴 todo
"""


def test_the_heading_parenthetical_form_links_a_task_to_its_cr() -> None:
    """cradle-core's documented convention is ``## Major Task N (CR-NNN): ...``
    (and ``(A1, CR-003)``), not a bracketed tag, in the heading."""
    tasks = {t["external_ref"]: t for t in hq.parse_plan(HEADING_FORM_PLAN)["tasks"]}
    assert tasks["1"]["cr_refs"] == ["CR-004"]
    assert tasks["1.1"]["cr_refs"] == ["CR-004"]
    assert tasks["1.2"]["cr_refs"] == []
    assert tasks["2"]["cr_refs"] == ["CR-003"]
    # Glued to another word, or too short to be a CR code: no link.
    assert tasks["3"]["cr_refs"] == []
