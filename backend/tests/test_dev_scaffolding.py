"""Tests for the development-phase scaffolding files shipped at the
project root: start/stop scripts (Windows + Unix) and the development
plan template.

These are docs/scripts, not Python code — so the tests are smoke checks
on existence + key landmarks. The goal is loud failure if anyone
accidentally deletes one or breaks its contract (e.g., script no longer
references the right port, template loses its status legend).
"""

from __future__ import annotations

from pathlib import Path

import pytest

# Resolve to the repo root from this test file: backend/tests → backend → root
_ROOT = Path(__file__).resolve().parent.parent.parent


# ─── Start / stop scripts ──────────────────────────────────────────


@pytest.mark.parametrize("name", ["start.bat", "stop.bat", "start.sh", "stop.sh"])
def test_dev_script_exists_at_root(name: str) -> None:
    """Devs rely on these for local boot. The file must be at the repo
    root (not in scripts/ or backend/) so the typical `./start.sh`
    invocation works without path arguments."""
    p = _ROOT / name
    assert p.exists(), f"missing developer convenience script: {p}"
    assert p.is_file()
    assert p.stat().st_size > 0, f"{name} is empty"


def test_start_scripts_reference_backend_and_frontend_ports() -> None:
    """If the port numbers ever drift between Makefile / settings.py /
    these scripts, devs hit confusing 'connection refused' errors. Pin
    that both scripts reference the canonical ports."""
    for script in ("start.bat", "start.sh"):
        content = (_ROOT / script).read_text(encoding="utf-8")
        assert "8000" in content, f"{script} must reference backend port 8000"
        assert "5173" in content, f"{script} must reference frontend port 5173"


def test_stop_bat_targets_same_ports_as_start_bat() -> None:
    """Windows stop.bat uses port-discovery (netstat → PID → taskkill)
    because the start-spawned cmd windows aren't tracked by PID file.
    Pin that the ports match start.bat — stop targeting different ports
    appears to succeed but leaves zombies."""
    content = (_ROOT / "stop.bat").read_text(encoding="utf-8")
    assert "8000" in content
    assert "5173" in content


def test_stop_sh_targets_pids_written_by_start_sh() -> None:
    """Unix stop.sh works by PID file (.run/backend.pid + frontend.pid),
    not by port — start.sh writes those PIDs when backgrounding. This is
    deliberate: PID is unambiguous; port-based discovery would kill any
    other dev process that happened to be on the same port. Pin the
    contract instead of the port numbers."""
    content = (_ROOT / "stop.sh").read_text(encoding="utf-8")
    assert ".run/${proc}.pid" in content or ".run/backend.pid" in content, (
        "stop.sh must read PID files from .run/ — that's where start.sh writes them")
    assert "backend" in content and "frontend" in content


def test_unix_scripts_have_shebang() -> None:
    """Sourced or invoked directly, shell scripts MUST have a #!
    so they're not at the mercy of the dev's current SHELL."""
    for script in ("start.sh", "stop.sh"):
        first_line = (_ROOT / script).read_text(encoding="utf-8").splitlines()[0]
        assert first_line.startswith("#!"), (
            f"{script} missing shebang; got first line {first_line!r}")


# ─── docs/protocols/REPORTING.md — Status reporting format ─────────
#
# The rendering rules (progress-bar chars, tree-drawing chars, the three
# status formats) live in docs/protocols/REPORTING.md, not CLAUDE.md —
# CLAUDE.md only points there ("Read docs/protocols/REPORTING.md ... before
# rendering") so the prompt-context stays light. These tests pin the
# *content*, so they read the file that actually carries it — they used to
# read CLAUDE.md directly and broke when the content moved to its own
# protocol doc.


_CLAUDE_MD = _ROOT / "CLAUDE.md"
# The development phase's procedure, read when building starts (CRADLE-DECISIONS.md #119).
_DEV_PLAN_MD = _ROOT / "docs" / "protocols" / "DEVELOPMENT-PLAN.md"
# Every procedure root CLAUDE.md sends a session to. Root carries only the pointer,
# so the pointer is load-bearing: lose it and the procedure is never read.
_PROCEDURES = ("AGENT-MD-RECONCILE.md", "BRD-INTERVIEW.md", "DEVELOPMENT-PLAN.md",
               "CLIENT-REQUEST-INTAKE.md", "SDK-LINKAGE.md", "REPORTING.md")
# The rendering contract itself lives here; CLAUDE.md points at it and
# requires it be read at the start of every development plan. That split
# is why these assertions target REPORTING.md, not CLAUDE.md.
_REPORTING_MD = _ROOT / "docs" / "protocols" / "REPORTING.md"


def test_claude_md_describes_status_reporting() -> None:
    """Claude Code's status-reporting contract (progress bars, full
    status dumps, sub-task trees) is required by the development-phase
    procedure. If the section disappears, sessions silently revert to
    plain-text status updates and the dev loses the rendered milestone
    moments."""
    body = _DEV_PLAN_MD.read_text(encoding="utf-8")
    assert "Status reporting" in body, (
        "DEVELOPMENT-PLAN.md must document the status-reporting format under "
        "the Development phase section")


def test_claude_md_points_at_the_reporting_protocol() -> None:
    """CLAUDE.md no longer carries the rendering contract itself, so the
    pointer to REPORTING.md is now load-bearing: lose it and a session
    never reads the formats at all."""
    body = _CLAUDE_MD.read_text(encoding="utf-8")
    assert "docs/protocols/REPORTING.md" in body, (
        "CLAUDE.md must point at docs/protocols/REPORTING.md — without the "
        "reference the reporting formats are never loaded into a session")
    assert _REPORTING_MD.exists(), f"missing reporting protocol: {_REPORTING_MD}"


def test_reporting_md_pins_progress_bar_chars() -> None:
    """Progress-bar rendering uses Unicode block characters (█ filled,
    ░ empty) so it reads as a graphic, not as text. Pin the chars so
    no one swaps them for `=`/`-` and degrades the rendering."""
    body = _REPORTING_MD.read_text(encoding="utf-8")
    assert "█" in body, "REPORTING.md must specify █ (FULL BLOCK) for filled"
    assert "░" in body, "REPORTING.md must specify ░ (LIGHT SHADE) for empty"


def test_reporting_md_pins_three_status_formats() -> None:
    """Three rendering formats: compact major-done, full status,
    in-progress sub-task view. Each has a distinct context (per-commit
    milestone vs explicit-ask vs orientation refresh). If the
    distinction collapses, status reports degrade to one-size-fits-all."""
    body = _REPORTING_MD.read_text(encoding="utf-8")
    assert "Compact major-task-done" in body or "major-task-done" in body
    assert "Full status update" in body or "full status" in body.lower()
    assert "In-progress sub-task" in body or "sub-task view" in body


def test_reporting_md_pins_status_markers_and_tree_drawing() -> None:
    """Status markers and tree characters are the visual rhythm. They
    must match the plan-template markers exactly — otherwise a status
    report says one thing and the plan says another."""
    body = _REPORTING_MD.read_text(encoding="utf-8")
    for marker in ("🔴", "🟡", "🟢"):
        assert marker in body, f"REPORTING.md missing status marker {marker!r}"
    # Tree-drawing characters for sub-task lists
    assert "├─" in body, (
        "REPORTING.md must specify ├─ (middle child) for sub-task trees")
    assert "└─" in body, (
        "REPORTING.md must specify └─ (last child) for sub-task trees")


# --- Compose healthchecks ------------------------------------------


@pytest.mark.parametrize(
    ("compose_name", "dockerfile_name"),
    [
        ("docker-compose.dev.yml", "Dockerfile.dev"),
        ("docker-compose.yml", "Dockerfile"),
    ],
)
def test_backend_healthcheck_binary_is_installed_in_its_image(
    compose_name: str, dockerfile_name: str
) -> None:
    """A healthcheck shelling out to a binary its own image lacks fails in the
    worst possible way: quietly. `up -d` reports success, the backend never
    reports healthy, and the frontend -- which gates on
    `condition: service_healthy` -- sits in Created forever, with no error
    anyone would think to go looking for.

    This shipped broken: docker-compose.dev.yml healthchecked with curl while
    backend/Dockerfile.dev never installed it, so the Docker dev stack could not
    bring the frontend up at all. The production Dockerfile did install it, which
    is exactly why the discrepancy survived unnoticed.
    """
    compose = (_ROOT / compose_name).read_text(encoding="utf-8")
    if "curl" not in compose:
        pytest.skip(f"{compose_name} no longer uses curl in a healthcheck")
    dockerfile = (_ROOT / "backend" / dockerfile_name).read_text(encoding="utf-8")
    assert "curl" in dockerfile, (
        f"{compose_name} healthchecks with curl, but backend/{dockerfile_name} "
        f"never installs it -- the check fails with 'curl: not found' and any "
        f"service gated on service_healthy never starts")


# ─── Development plan template ─────────────────────────────────────


_PLAN_TEMPLATE = _ROOT / "docs" / "templates" / "development-plan-template.md"


def test_development_plan_template_exists() -> None:
    """Claude Code copies this to DEVELOPMENT_PLAN.md when entering the
    development phase (see docs/protocols/DEVELOPMENT-PLAN.md). If it
    vanishes, the workflow breaks silently."""
    assert _PLAN_TEMPLATE.exists(), (
        f"missing plan template: {_PLAN_TEMPLATE}. "
        f"Claude Code copies this when development starts.")


def test_development_plan_template_carries_key_landmarks() -> None:
    """The template defines the contract for every per-phase plan:
    status legend, AGENT.md cross-references, Done-when criterion,
    Major Task scaffolding. Drifting away from this shape would
    silently degrade every future plan."""
    body = _PLAN_TEMPLATE.read_text(encoding="utf-8")
    # Status legend — the four markers Claude Code updates as work progresses
    for marker in ("🔴", "🟡", "🟢"):
        assert marker in body, (
            f"plan template missing status marker {marker!r} — "
            f"Claude Code's progress updates depend on these")
    # Cross-reference to AGENT.md sections — plans MUST trace back to BRD
    assert "AGENT.md" in body, "plan template must reference AGENT.md"
    assert "§" in body, (
        "plan template should cite AGENT.md sections — §5, §11, §12 etc.")
    # The Done-when contract for major tasks
    assert "Done when" in body, (
        "plan template missing 'Done when' acceptance criterion section")
    # Major Task scaffolding
    assert "Major Task 1" in body
    assert "Major Task 2" in body
    # Sub-tasks
    assert "Sub-tasks" in body


def test_development_plan_template_does_not_carry_commit_hash_field() -> None:
    """Plans do NOT track commit hashes per major task. That field was
    in v1 of the template but created a chicken-and-egg snag (hash only
    exists post-commit + 'never amend' rule → no clean way to fill it).
    Removed in favor of git log + the rendered status report. If the
    field reappears in the template, the same snag returns for every
    future Cradle agent."""
    body = _PLAN_TEMPLATE.read_text(encoding="utf-8")
    # Look for any leftover "### Commit" header — the v1 slot shape.
    assert "### Commit" not in body, (
        "plan template carries a leftover '### Commit' header — "
        "v1 had this slot per major task; we removed it because it "
        "couldn't be filled at commit time without amending. The hash "
        "lives in the rendered status report and git log instead.")


def test_claude_md_pins_commit_hash_not_in_plan() -> None:
    """The reason the Commit field was removed must be findable in
    the development-phase procedure so future sessions don't 're-add it for
    completeness' and silently re-introduce the chicken-and-egg snag."""
    body = _DEV_PLAN_MD.read_text(encoding="utf-8")
    assert "does **not** track commit hashes" in body or \
           "does not track commit hashes" in body, (
        "DEVELOPMENT-PLAN.md must explicitly state that plans don't carry "
        "commit hashes per task — otherwise the snag returns when "
        "a future session 'fixes' the template by adding the slot")


_MANDATORY = ("Roles and groups", "Organization and agents", "Agent runtime", "Screens",
              "Post-implementation hardening")


def test_development_plan_template_carries_the_mandatory_majors_in_order() -> None:
    """A per-user project's plan must build its groups, org chart and agent seats,
    agent runtime and screens — the readiness review found plans that silently
    skipped them (CRADLE-DECISIONS.md #48). Each heading must also parse the way
    hq_report.py reads plan headings, or Luthen HQ would never see the task."""
    from scripts.hq_report import _MAJOR

    body = _PLAN_TEMPLATE.read_text(encoding="utf-8")
    headings = [m.group(3) for line in body.splitlines() if (m := _MAJOR.match(line))]
    mandatory = [h for h in headings if h in _MANDATORY]
    assert mandatory == list(_MANDATORY)
    assert headings[-1] == "Post-implementation hardening"


def test_development_plan_template_names_the_tools_each_mandatory_task_uses() -> None:
    body = _PLAN_TEMPLATE.read_text(encoding="utf-8")
    for needle in ("make authz-grant", "make org-import", "org_templates/",
                   "05-authz-admin.md", "06-virtual-employees.md", "org chart with its editor",
                   "setting up an agent by conversation", "Task 10", "AGENT-RUNTIME.md",
                   "SEAT_MODEL"):
        assert needle in body, needle


# ─── Production image and stack (readiness Task 7, CRADLE-DECISIONS.md #50) ──


def test_the_backend_image_installs_the_locked_dependencies_and_ships_its_scripts() -> None:
    """The image once pinned an old SDK by hand, missed psycopg/redis/CEL and left
    out scripts/ although server.py imports it — so it could not start."""
    dockerfile = (_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "uv sync --frozen" in dockerfile and "uv.lock" in dockerfile
    assert "hippodb-agent-sdk==" not in dockerfile  # the lock decides, not a hand list
    assert "COPY scripts/" in dockerfile and "COPY agent/" in dockerfile
    assert "\nUSER app" in dockerfile
    ignored = (_ROOT / "backend" / ".dockerignore").read_text(encoding="utf-8").split()
    assert "scripts/" not in ignored and ".env" in ignored


def test_every_file_the_backend_image_copies_is_committed() -> None:
    """uv.lock was once git-ignored while the image ran `uv sync --frozen` on it:
    the build worked on the maintainer's machine and failed on every fresh clone
    and in CI. A file the Dockerfile copies must exist and must not be ignored."""
    import re
    import shutil
    import subprocess  # nosec B404 - runs git with fixed arguments

    dockerfile = (_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    sources = [part for line in re.findall(r"^COPY (?!--from)(.+)$", dockerfile, re.M)
               for part in line.split()[:-1] if not part.startswith("--")]
    assert "uv.lock" in sources
    git = shutil.which("git")
    for source in sources:
        path = _ROOT / "backend" / source
        assert path.exists(), f"backend/Dockerfile copies {source}, which does not exist"
        if git is None:
            continue
        ignored = subprocess.run(  # nosec B603 - fixed command, no shell
            [git, "check-ignore", "-q", str(path)], cwd=_ROOT, check=False)
        if ignored.returncode == 128:
            pytest.skip("not a git checkout")
        assert ignored.returncode == 1, f"backend/{source} is git-ignored but the image needs it"


def test_the_production_stack_publishes_only_the_tls_proxy() -> None:
    yaml = pytest.importorskip("yaml")
    stack = yaml.safe_load((_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    services = stack["services"]
    assert set(services) == {"caddy", "frontend", "backend", "redis"}
    assert [name for name, s in services.items() if "ports" in s] == ["caddy"]
    assert all(s.get("restart") == "unless-stopped" for s in services.values())
    backend = services["backend"]
    assert "/api/health/ready" in " ".join(backend["healthcheck"]["test"])
    assert backend["environment"]["EVENT_BUS"] == "redis"
    assert "HIPPODB_URL" not in backend["environment"]  # .env decides; no dead service


def test_the_tls_proxy_streams_chat_without_buffering() -> None:
    caddyfile = (_ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert "{$DOMAIN}" in caddyfile and "reverse_proxy frontend:80" in caddyfile
    assert "flush_interval -1" in caddyfile


def test_no_test_reads_the_repos_own_agent_md() -> None:
    """A project's AGENT.md is locked and filled in, and its DECISIONS.md holds its
    own decisions; Cradle Core's are pristine. A test reading the repo's own copy
    passes here and fails in every project — the pilot met three (F3, F15, F16).
    Read the template, Cradle's own CRADLE-DECISIONS.md, or a fixture instead."""
    import re

    reads_repo_file = re.compile(
        r'(_ROOT|ROOT|REPO|_REPO)\s*/\s*"AGENT\.md"|Path\(wiz\.AGENT_MD\)|wiz\.AGENT_MD\.read_text'
        r'|"decisions"\s*/\s*"DECISIONS\.md"\)\.read_text|\(\s*root\s*/\s*"DECISIONS\.md"\s*\)\.read_text')
    here = Path(__file__).name
    offenders = [f"{p.relative_to(_ROOT)}:{n}"
                 for p in sorted((_ROOT / "backend" / "tests").rglob("*.py")) if p.name != here
                 for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
                 if reads_repo_file.search(line)]
    assert not offenders, f"tests reading the repo's own AGENT.md: {offenders}"


def test_claude_md_points_at_every_procedure() -> None:
    """Root CLAUDE.md keeps the rules and sends a session to each procedure
    when it applies (CRADLE-DECISIONS.md #119). Each pointer, and the file
    it names, must exist — a dropped pointer means that procedure is never
    read, with no error."""
    body = _CLAUDE_MD.read_text(encoding="utf-8")
    for name in _PROCEDURES:
        assert f"docs/protocols/{name}" in body, f"root CLAUDE.md never points at {name}"
        assert (_ROOT / "docs" / "protocols" / name).exists(), f"missing protocol: {name}"
