"""Tests for the init wizard's pure render functions.

The interactive prompt is excluded from coverage (``# pragma: no cover``)
because TTY input isn't testable here. Everything else is verified.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from scripts import init as wiz

# ── Fixtures ─────────────────────────────────────────────────────────


@pytest.fixture
def answers() -> wiz.WizardAnswers:
    return wiz.WizardAnswers(
        name="Acorn",
        domain="misc",
        one_line="I am Acorn, the cradle every HippoDb agent grows from.",
        voice="warm + competent",
        traits=("thoughtful", "precise", "kind"),
        languages=("en", "fr"),
        fabric_strategy="per-user",
        app_db_url="postgresql://cradle:cradle@postgres:5432/cradle_agent",
    )


# Pristine fixtures for the files the wizard MUTATES. Reading from the
# live working tree was a latent bug — once ``make init`` had run, the
# wizard tests would compare against the wizard's OWN output instead of
# the pristine template, producing false greens or spurious failures.
# Vendor pristine snapshots here so the tests stay stable across runs.
# .env.example is NEVER mutated (the wizard reads it and writes .env),
# so that fixture can keep reading the source-of-truth path directly.
_FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(autouse=True)
def _no_compose_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """apply() never renames the repo's own compose projects in a test."""
    monkeypatch.setattr(wiz, "COMPOSE_FILES", ())


@pytest.fixture
def env_template() -> str:
    return (Path(wiz.ENV_EXAMPLE)).read_text(encoding="utf-8")


@pytest.fixture
def role_source() -> str:
    return (_FIXTURES / "role_py_template.py").read_text(encoding="utf-8")


@pytest.fixture
def agent_md() -> str:
    return (_FIXTURES / "agent_md_template.md").read_text(encoding="utf-8")


@pytest.fixture
def decisions_md() -> str:
    return (_FIXTURES / "decisions_md_template.md").read_text(encoding="utf-8")


# ── slugify / hostname derivation ────────────────────────────────────


def test_slugify_handles_punctuation_and_case() -> None:
    assert wiz.slugify("  Hello, World!  ") == "hello-world"
    assert wiz.slugify("Astro Agent v2") == "astro-agent-v2"
    assert wiz.slugify("") == ""


def test_derive_hostname_format(answers: wiz.WizardAnswers) -> None:
    assert wiz.derive_hostname("Acorn", "misc") == "behaviol.misc.acorn"
    assert wiz.derive_hostname("Astro Agent", "Astrology") == "behaviol.astrology.astro-agent"


def test_derive_hostname_falls_back_for_empty_inputs() -> None:
    assert wiz.derive_hostname("", "") == "behaviol.misc.agent"
    assert wiz.derive_hostname("!!", "??") == "behaviol.misc.agent"


def test_hostname_property_uses_derive(answers: wiz.WizardAnswers) -> None:
    assert answers.hostname == "behaviol.misc.acorn"


def _env_value(text: str, key: str) -> str:
    """The value render_env would consider assigned to ``key``.

    Mirrors render_env's own line parsing (skip comments, split on the first
    ``=``) so assertions are about the assignment, not about any comment that
    happens to contain the same substring.
    """
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") or "=" not in stripped:
            continue
        name, _, value = stripped.partition("=")
        if name.strip() == key:
            return value.strip()
    raise AssertionError(f"{key} is not assigned anywhere in the template")


# ── render_env ───────────────────────────────────────────────────────


def test_render_env_substitutes_known_keys(
    answers: wiz.WizardAnswers, env_template: str
) -> None:
    out = wiz.render_env(answers, env_template)
    assert "AGENT_NAME=Acorn" in out
    assert "AGENT_HOSTNAME=behaviol.misc.acorn" in out
    assert "AGENT_LANGUAGES=en,fr" in out
    assert "FABRIC_STRATEGY=per-user" in out
    assert _env_value(out, "APP_DB_URL") == (
        "postgresql://cradle:cradle@postgres:5432/cradle_agent"
    )


def test_render_env_leaves_app_db_url_empty_for_a_single_fabric_agent(
    answers: wiz.WizardAnswers, env_template: str
) -> None:
    """Single-fabric agents never open a connection, so the wizard does not ask
    and nothing should be written. An invented value would be worse than none:
    this is exactly the case where a fresh agent could end up pointed at
    somebody else's database.
    """
    single = replace(answers, fabric_strategy="single", app_db_url="")
    assert _env_value(wiz.render_env(single, env_template), "APP_DB_URL") == ""


def test_env_example_ships_no_sqlite_url(env_template: str) -> None:
    """The template is what `make init` renders from, so a leftover sqlite URL
    here would hand every new project a value the backend now rejects.

    Asserted on the parsed assignment rather than the raw text: the surrounding
    comments legitimately mention SQLite (explaining that it was retired) and
    show an example postgresql:// URL.
    """
    assert _env_value(env_template, "APP_DB_URL") == ""


def test_render_env_preserves_comments_and_unknown_keys(
    answers: wiz.WizardAnswers, env_template: str
) -> None:
    out = wiz.render_env(answers, env_template)
    assert "# ── Agent identity" in out  # comment header preserved
    assert "JWT_TTL_HOURS=72" in out  # unmodified key preserved


# ── render_role_persona ──────────────────────────────────────────────


def test_render_role_persona_replaces_block(
    answers: wiz.WizardAnswers, role_source: str
) -> None:
    out = wiz.render_role_persona(answers, role_source)
    assert "name='Acorn'" in out
    assert "voice='warm + competent'" in out
    assert "('thoughtful', 'precise', 'kind')" in out
    assert "('en', 'fr')" in out


def test_render_role_persona_handles_empty_traits(role_source: str) -> None:
    a = wiz.WizardAnswers(
        name="Bare", domain="d", one_line="o", voice="v",
        traits=(), languages=("en",), fabric_strategy="single",
    )
    out = wiz.render_role_persona(a, role_source)
    assert "traits=()" in out


def test_render_role_persona_raises_when_block_missing() -> None:
    with pytest.raises(ValueError, match="PERSONA block"):
        wiz.render_role_persona(
            wiz.WizardAnswers(
                name="X", domain="d", one_line="o", voice="v",
                traits=(), languages=("en",), fabric_strategy="single",
            ),
            "this file has no persona block",
        )


def test_render_role_persona_with_nonempty_traits_produces_valid_python(
    answers: wiz.WizardAnswers, role_source: str
) -> None:
    """Regression: the original wizard used a regex with ``[^)]*`` to match
    the Persona body. Non-empty traits like ``('a', 'b')`` contain a
    closing paren, which truncated the match — substitution left orphan
    lines (the original ``languages=`` row and the outer ``)``) dangling
    after the new block. ast.parse failed and the wizard output was
    broken Python. Caught during end-to-end testing.

    Pin: the rendered file must always be valid Python regardless of
    traits cardinality."""
    import ast
    out = wiz.render_role_persona(answers, role_source)
    ast.parse(out)  # raises SyntaxError on the buggy output


def test_render_role_persona_leaves_no_orphan_lines(
    answers: wiz.WizardAnswers, role_source: str
) -> None:
    """Tighter regression check: the source has exactly ONE ``PERSONA =``
    line and exactly ONE ``Persona(`` literal. After rendering, the
    output must too — the bug produced two ``PERSONA =`` substrings (new
    block + leftover prefix) or stray ``languages=`` rows beyond the
    new block."""
    out = wiz.render_role_persona(answers, role_source)
    assert out.count("PERSONA = Persona(") == 1, (
        "buggy regex left a partial PERSONA = block before the new one")
    # Exactly one languages= line: the new one. The original pristine
    # role.py has one; substitution should replace it, not append.
    assert out.count("languages=") == 1, (
        "orphan ``languages=`` line survived substitution — paren counter "
        "must consume the whole literal, not stop at the first inner ``)``")


def test_persona_block_span_handles_nested_parens() -> None:
    """Unit test for the paren counter helper directly. Multi-element
    tuples, nested function calls, parens in string literals — the
    helper has to track depth, not pattern-match the closing token."""
    src = (
        "PERSONA = Persona(\n"
        "    name='X',\n"
        "    traits=('a', 'b', 'c'),\n"  # closing tuple paren
        "    extra=foo(bar),\n"          # nested call
        "    note='value with )',\n"     # paren in string — TOLERATED LIMIT
        ")\n"
        "OTHER = something\n"
    )
    span = wiz._persona_block_span(src)
    assert span is not None
    start, end = span
    assert src[start:end].startswith("PERSONA = Persona(")
    assert src[start:end].endswith(")")
    assert "OTHER" not in src[start:end], (
        "paren counter ran past the closing ) of the Persona literal")


def test_persona_block_span_returns_none_on_unbalanced() -> None:
    """Unterminated Persona( — the helper must NOT loop forever or
    raise; it should return None so the caller raises ValueError with
    a clear message."""
    assert wiz._persona_block_span("PERSONA = Persona(\n  name='X',\n") is None


def test_persona_block_span_returns_none_when_absent() -> None:
    assert wiz._persona_block_span("nothing here") is None


# ── render_front_matter ──────────────────────────────────────────────


def test_render_front_matter_updates_known_keys(
    answers: wiz.WizardAnswers, agent_md: str
) -> None:
    out = wiz.render_front_matter(answers, agent_md)
    assert "agent_name: Acorn" in out
    assert "agent_hostname: behaviol.misc.acorn" in out
    assert "fabric_strategy: per-user" in out
    assert "languages: [en, fr]" in out
    # Wizard flips brd_status from `pristine` to `drafted` so Claude Code
    # detects "mechanical fields done, deep BRD pending" on next session.
    assert "brd_status: drafted" in out


def test_render_front_matter_raises_without_marker() -> None:
    with pytest.raises(ValueError, match="front-matter"):
        wiz.render_front_matter(
            wiz.WizardAnswers(
                name="X", domain="d", one_line="o", voice="v",
                traits=(), languages=("en",), fabric_strategy="single",
            ),
            "no front-matter here\n",
        )


def test_render_front_matter_appends_missing_keys() -> None:
    minimal = "---\nfoo: bar\n---\nbody\n"
    a = wiz.WizardAnswers(
        name="N", domain="d", one_line="o", voice="v",
        traits=(), languages=("en",), fabric_strategy="single",
    )
    out = wiz.render_front_matter(a, minimal)
    assert "foo: bar" in out  # preserved
    assert "agent_name: N" in out  # appended


# ── render_section_1_identity / §7 / §13 / §14 ───────────────────────


def test_render_section_1_identity_locks_status(
    answers: wiz.WizardAnswers, agent_md: str
) -> None:
    out = wiz.render_section_1_identity(answers, agent_md)
    assert "**Status:** 🟢 `[LOCKED]`" in out
    assert "**Product name:** Acorn" in out
    assert "identity is its seat" in out
    assert '"I am Acorn, the cradle every HippoDb agent grows from."' in out
    assert "thoughtful, precise, kind" in out


def test_render_section_1_identity_raises_when_section_missing() -> None:
    with pytest.raises(ValueError, match="§1 Identity"):
        wiz.render_section_1_identity(
            wiz.WizardAnswers(
                name="X", domain="d", one_line="o", voice="v",
                traits=(), languages=("en",), fabric_strategy="single",
            ),
            "## 99. Misc\n",
        )


def test_render_section_7_updates_fabric_strategy(
    answers: wiz.WizardAnswers, agent_md: str
) -> None:
    out = wiz.render_section_7_fabric(answers, agent_md)
    assert "Fabric strategy:** **per-user**" in out


def test_render_section_7_no_op_when_line_missing(answers: wiz.WizardAnswers) -> None:
    src = "## 7. Architecture\nno bullet here\n"
    assert wiz.render_section_7_fabric(answers, src) == src


def test_append_decision_replaces_seed_row(answers: wiz.WizardAnswers, decisions_md: str) -> None:
    out = wiz.append_decision(answers, decisions_md, today="2026-05-04")
    assert "First entry" not in out
    assert "Initialized via Cradle wizard" in out
    assert "2026-05-04" in out
    assert "fabric_strategy=per-user" in out


def test_append_decision_increments_number_on_re_run(
    answers: wiz.WizardAnswers, decisions_md: str
) -> None:
    once = wiz.append_decision(answers, decisions_md, today="2026-05-04")
    twice = wiz.append_decision(answers, once, today="2026-05-05")
    # Should now contain a "| 2 |" row
    assert "| 2 | 2026-05-05 |" in twice


def test_append_decision_no_op_without_table() -> None:
    a = wiz.WizardAnswers(
        name="X", domain="d", one_line="o", voice="v",
        traits=(), languages=("en",), fabric_strategy="single",
    )
    assert wiz.append_decision(a, "no decisions table here") == "no decisions table here"


def test_resolve_q1_marks_resolved(answers: wiz.WizardAnswers, agent_md: str) -> None:
    out = wiz.resolve_q1(answers, agent_md, today="2026-05-04")
    assert "✅ resolved 2026-05-04 → see Decision 1" in out
    # Original 🔴 marker on Q1 line replaced; Q2 still 🔴
    q1_line = next(line for line in out.splitlines() if line.startswith("| Q1 "))
    assert "🔴" not in q1_line
    assert any("| Q2 " in line and "🔴" in line for line in out.splitlines())


# ── update_agent_md (orchestrator) ───────────────────────────────────


def test_update_agent_md_applies_all_edits(answers: wiz.WizardAnswers, agent_md: str) -> None:
    out = wiz.update_agent_md(answers, agent_md, today="2026-05-04")
    # Front-matter updated
    assert "agent_name: Acorn" in out
    # §1 locked
    assert "**Status:** 🟢 `[LOCKED]`" in out
    # §7 fabric
    assert "Fabric strategy:** **per-user**" in out
    # §13 is untouched here — it's a pointer to docs/decisions/DECISIONS.md,
    # written separately by append_decision() in apply()
    assert "docs/decisions/DECISIONS.md" in out
    # §14 Q1 resolved
    assert "✅ resolved 2026-05-04" in out


# ── apply() — round-trip via tmp files ───────────────────────────────


def test_apply_writes_all_four_files(
    answers: wiz.WizardAnswers,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    agent_md: str,
    role_source: str,
    decisions_md: str,
) -> None:
    # Stage isolated copies of the four target files in tmp_path so apply()
    # doesn't clobber the real repo — from the pristine fixtures, never the
    # repo's own files: a project's AGENT.md is locked, and apply() refuses.
    env_dst = tmp_path / ".env"
    env_template = tmp_path / ".env.example"
    role_dst = tmp_path / "role.py"
    md_dst = tmp_path / "AGENT.md"
    decisions_dst = tmp_path / "DECISIONS.md"

    env_template.write_text(Path(wiz.ENV_EXAMPLE).read_text(encoding="utf-8"), encoding="utf-8")
    role_dst.write_text(role_source, encoding="utf-8")
    md_dst.write_text(agent_md, encoding="utf-8")
    decisions_dst.write_text(decisions_md, encoding="utf-8")

    monkeypatch.setattr(wiz, "ENV_EXAMPLE", env_template)
    monkeypatch.setattr(wiz, "ENV_FILE", env_dst)
    monkeypatch.setattr(wiz, "ROLE_FILE", role_dst)
    monkeypatch.setattr(wiz, "AGENT_MD", md_dst)
    monkeypatch.setattr(wiz, "DECISIONS_MD", decisions_dst)

    written = wiz.apply(answers)
    assert len(written) == 4
    assert env_dst.exists() and "AGENT_NAME=Acorn" in env_dst.read_text(encoding="utf-8")
    assert "name='Acorn'" in role_dst.read_text(encoding="utf-8")
    assert "docs/decisions/DECISIONS.md" in md_dst.read_text(encoding="utf-8")
    assert "Initialized via Cradle wizard" in decisions_dst.read_text(encoding="utf-8")


def test_apply_merges_into_existing_env(
    answers: wiz.WizardAnswers,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    agent_md: str,
    role_source: str,
    decisions_md: str,
) -> None:
    existing = "AGENT_NAME=OldName\nMY_SECRET=do-not-overwrite\nAGENT_LANGUAGES=de\n"
    env_dst = tmp_path / ".env"
    env_dst.write_text(existing, encoding="utf-8")
    role_dst = tmp_path / "role.py"
    md_dst = tmp_path / "AGENT.md"
    decisions_dst = tmp_path / "DECISIONS.md"
    role_dst.write_text(role_source, encoding="utf-8")
    md_dst.write_text(agent_md, encoding="utf-8")
    decisions_dst.write_text(decisions_md, encoding="utf-8")

    monkeypatch.setattr(wiz, "ENV_FILE", env_dst)
    monkeypatch.setattr(wiz, "ROLE_FILE", role_dst)
    monkeypatch.setattr(wiz, "AGENT_MD", md_dst)
    monkeypatch.setattr(wiz, "DECISIONS_MD", decisions_dst)

    written = wiz.apply(answers)
    result = env_dst.read_text(encoding="utf-8")

    assert str(env_dst) in written              # .env was written
    assert "AGENT_NAME=Acorn" in result         # identity updated
    assert "AGENT_LANGUAGES=en,fr" in result    # identity updated
    assert "MY_SECRET=do-not-overwrite" in result  # secret preserved


# ── compose project names — each project's own (pilot F34) ───────────


def test_compose_project_is_named_after_the_agent(answers: wiz.WizardAnswers) -> None:
    root = Path(wiz.ROOT)
    dev = (root / "docker-compose.dev.yml").read_text(encoding="utf-8")
    prod = (root / "docker-compose.yml").read_text(encoding="utf-8")
    desk = replace(answers, name="Garage Desk")
    assert "\nname: garage-desk-dev\n" in wiz.render_compose_name(desk, dev, "-dev")
    assert "\nname: garage-desk\n" in wiz.render_compose_name(desk, prod, "")
    # Only the project name changes: a service's own `name:` would be indented.
    changed = wiz.render_compose_name(desk, dev, "-dev").splitlines()
    assert [a for a, b in zip(changed, dev.splitlines(), strict=True) if a != b] == ["name: garage-desk-dev"]
    assert "name: agent-dev" in wiz.render_compose_name(replace(answers, name="!!"), dev, "-dev")


def test_no_container_has_a_fixed_name() -> None:
    """A fixed container_name is shared by every project made from Cradle."""
    for compose in ("docker-compose.dev.yml", "docker-compose.yml"):
        lines = (Path(wiz.ROOT) / compose).read_text(encoding="utf-8").splitlines()
        assert not [line for line in lines if line.strip().startswith("container_name:")]


def test_apply_names_the_compose_projects(
    answers: wiz.WizardAnswers,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    role_source: str,
    agent_md: str,
    decisions_md: str,
) -> None:
    _stage_apply_targets(tmp_path, monkeypatch, agent_md, role_source, decisions_md)
    dev, prod = tmp_path / "docker-compose.dev.yml", tmp_path / "docker-compose.yml"
    dev.write_text("name: cradle-agent-dev\nservices: {}\n", encoding="utf-8")
    prod.write_text("name: cradle-agent\nservices: {}\n", encoding="utf-8")
    monkeypatch.setattr(wiz, "COMPOSE_FILES", ((dev, "-dev"), (prod, ""), (tmp_path / "absent.yml", "")))

    written = wiz.apply(answers)

    assert written[-2:] == [str(dev), str(prod)]  # an absent compose file is skipped
    assert dev.read_text(encoding="utf-8").startswith("name: acorn-dev\n")
    assert prod.read_text(encoding="utf-8").startswith("name: acorn\n")


def test_apply_raises_when_template_missing(
    answers: wiz.WizardAnswers,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(wiz, "ENV_EXAMPLE", tmp_path / "missing.env.example")
    monkeypatch.setattr(wiz, "ENV_FILE", tmp_path / ".env")  # absent → template is needed
    monkeypatch.setattr(wiz, "AGENT_MD", tmp_path / "AGENT.md")  # absent: never the repo's
    with pytest.raises(FileNotFoundError):
        wiz.apply(answers)


# ── default_one_line — Hipo Agent branding (not "HippoDb agent") ────


def test_default_one_line_uses_hipo_agent_branding() -> None:
    out = wiz.default_one_line("Acorn")
    assert "Hipo Agent" in out
    assert "HippoDb" not in out
    assert out == "I am Acorn, a Hipo Agent."


# ── existing_brd_status ──────────────────────────────────────────────


def test_existing_brd_status_none_when_file_absent(tmp_path: Path) -> None:
    assert wiz.existing_brd_status(tmp_path / "AGENT.md") is None


def test_existing_brd_status_none_when_no_front_matter(tmp_path: Path) -> None:
    p = tmp_path / "AGENT.md"
    p.write_text("# no front matter here\n", encoding="utf-8")
    assert wiz.existing_brd_status(p) is None


def test_existing_brd_status_reads_locked(tmp_path: Path) -> None:
    p = tmp_path / "AGENT.md"
    p.write_text("---\nbrd_status: locked\nfoo: bar\n---\nbody\n", encoding="utf-8")
    assert wiz.existing_brd_status(p) == "locked"


def test_existing_brd_status_reads_pristine(tmp_path: Path, agent_md: str) -> None:
    p = tmp_path / "AGENT.md"
    p.write_text(agent_md, encoding="utf-8")
    assert wiz.existing_brd_status(p) == "pristine"


def test_existing_brd_status_reads_drafted(tmp_path: Path) -> None:
    p = tmp_path / "AGENT.md"
    p.write_text("---\nbrd_status: drafted\n---\nbody\n", encoding="utf-8")
    assert wiz.existing_brd_status(p) == "drafted"


def test_existing_brd_status_none_when_key_absent(tmp_path: Path) -> None:
    p = tmp_path / "AGENT.md"
    p.write_text("---\nagent_name: X\n---\nbody\n", encoding="utf-8")
    assert wiz.existing_brd_status(p) is None


# ── check_lock_guard ─────────────────────────────────────────────────


@pytest.mark.parametrize("status", [None, "pristine", "drafted"])
def test_check_lock_guard_unaffected_for_common_path(status: str | None) -> None:
    # Neither --force nor its absence changes anything for the normal
    # pristine/drafted case — the required "don't regress the common
    # path" behavior.
    assert wiz.check_lock_guard(status, force=False) == (True, None)
    assert wiz.check_lock_guard(status, force=True) == (True, None)


def test_check_lock_guard_refuses_locked_without_force() -> None:
    allowed, message = wiz.check_lock_guard("locked", force=False)
    assert allowed is False
    assert message is not None
    assert "locked" in message.lower()


def test_check_lock_guard_allows_locked_with_force() -> None:
    allowed, message = wiz.check_lock_guard("locked", force=True)
    assert allowed is True
    assert message is not None
    assert "force" in message.lower()


# ── apply() — locked-BRD guard integration ───────────────────────────


def _stage_apply_targets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    agent_md_content: str,
    role_source: str,
    decisions_md: str,
) -> tuple[Path, Path, Path, Path]:
    """Stage isolated copies of the four apply() targets in tmp_path and
    monkeypatch the module globals to point at them, mirroring
    test_apply_writes_all_four_files' pattern."""
    env_template = tmp_path / ".env.example"
    role_dst = tmp_path / "role.py"
    md_dst = tmp_path / "AGENT.md"
    decisions_dst = tmp_path / "DECISIONS.md"

    env_template.write_text(Path(wiz.ENV_EXAMPLE).read_text(encoding="utf-8"), encoding="utf-8")
    role_dst.write_text(role_source, encoding="utf-8")
    md_dst.write_text(agent_md_content, encoding="utf-8")
    decisions_dst.write_text(decisions_md, encoding="utf-8")

    monkeypatch.setattr(wiz, "ENV_EXAMPLE", env_template)
    monkeypatch.setattr(wiz, "ENV_FILE", tmp_path / ".env")  # absent → uses template
    monkeypatch.setattr(wiz, "ROLE_FILE", role_dst)
    monkeypatch.setattr(wiz, "AGENT_MD", md_dst)
    monkeypatch.setattr(wiz, "DECISIONS_MD", decisions_dst)
    return role_dst, md_dst, decisions_dst, tmp_path / ".env"


def test_apply_refuses_when_agent_md_locked(
    answers: wiz.WizardAnswers,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    role_source: str,
    decisions_md: str,
) -> None:
    locked_md = "---\nbrd_status: locked\nagent_name: Real\n---\n## 1. Identity\nreal content\n"
    role_dst, md_dst, decisions_dst, env_dst = _stage_apply_targets(
        tmp_path, monkeypatch, locked_md, role_source, decisions_md
    )

    with pytest.raises(wiz.LockedBRDError, match="locked"):
        wiz.apply(answers)

    # Nothing was touched — the whole point of a read-before-write guard.
    assert not env_dst.exists()
    assert role_dst.read_text(encoding="utf-8") == role_source
    assert md_dst.read_text(encoding="utf-8") == locked_md
    assert decisions_dst.read_text(encoding="utf-8") == decisions_md


def test_apply_proceeds_when_locked_and_forced(
    answers: wiz.WizardAnswers,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    role_source: str,
    agent_md: str,
    decisions_md: str,
) -> None:
    # Use the real pristine-shaped fixture body (so update_agent_md's regexes
    # find §1/§7/decisions-table anchors) but with brd_status forced to
    # "locked", to isolate the guard from the rendering logic.
    locked_md = agent_md.replace("brd_status: pristine", "brd_status: locked", 1)
    assert "brd_status: locked" in locked_md

    role_dst, md_dst, decisions_dst, env_dst = _stage_apply_targets(
        tmp_path, monkeypatch, locked_md, role_source, decisions_md
    )

    written = wiz.apply(answers, force=True)

    assert len(written) == 4
    assert env_dst.exists()
    assert "name='Acorn'" in role_dst.read_text(encoding="utf-8")
    # force=True proceeds like a normal run: brd_status gets reset to drafted.
    assert "brd_status: drafted" in md_dst.read_text(encoding="utf-8")


def test_apply_unaffected_on_pristine_without_force_kwarg(
    answers: wiz.WizardAnswers,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    role_source: str,
    agent_md: str,
    decisions_md: str,
) -> None:
    """Regression guard: calling apply(answers) with no force kwarg at all
    (the pre-existing call signature) must still work on a pristine project —
    the common path is not allowed to regress."""
    _stage_apply_targets(tmp_path, monkeypatch, agent_md, role_source, decisions_md)
    written = wiz.apply(answers)
    assert len(written) == 4


# ── main()'s CLI wiring — --force flag parses cleanly ────────────────


def test_parse_args_force_flag() -> None:
    assert wiz._parse_args([]).force is False
    assert wiz._parse_args(["--force"]).force is True


# ── per-user by default, JWT secret, audit retention, next steps ───────


def _env_value(env: str, key: str) -> str | None:
    for line in env.splitlines():
        if line.startswith(f"{key}="):
            return line.partition("=")[2]
    return None


def _answer_by_prompt(mapping: dict[str, str]):
    def fake_input(prompt: str = "") -> str:
        return next((v for k, v in mapping.items() if k in prompt), "")

    return fake_input


def test_generate_jwt_secret_is_64_hex_and_fresh_each_time() -> None:
    first, second = wiz.generate_jwt_secret(), wiz.generate_jwt_secret()
    assert len(first) == 64 and int(first, 16) >= 0
    assert first != second


def test_render_env_replaces_the_placeholder_jwt_secret(
    answers: wiz.WizardAnswers, env_template: str
) -> None:
    secret = "a" * 64
    out = wiz.render_env(replace(answers, jwt_secret=secret), env_template)
    assert _env_value(out, "JWT_SECRET") == secret
    assert wiz.DEFAULT_JWT_SECRET not in out


def test_render_env_never_rotates_a_secret_already_in_use(answers: wiz.WizardAnswers) -> None:
    existing = "JWT_SECRET=the-teams-real-secret\nAGENT_NAME=old\n"
    out = wiz.render_env(replace(answers, jwt_secret="b" * 64), existing)
    assert _env_value(out, "JWT_SECRET") == "the-teams-real-secret"


def test_render_env_leaves_jwt_secret_alone_without_one(
    answers: wiz.WizardAnswers, env_template: str
) -> None:
    out = wiz.render_env(replace(answers, fabric_strategy="single"), env_template)
    assert _env_value(out, "JWT_SECRET") == wiz.DEFAULT_JWT_SECRET


def test_render_env_uncomments_and_sets_audit_retention(
    answers: wiz.WizardAnswers, env_template: str
) -> None:
    assert _env_value(env_template, "AUDIT_RETENTION_DAYS") is None  # ships commented
    out = wiz.render_env(replace(answers, audit_retention_days=2555), env_template)
    assert _env_value(out, "AUDIT_RETENTION_DAYS") == "2555"
    assert out.count("AUDIT_RETENTION_DAYS=") == 1


def test_render_env_leaves_audit_retention_commented_when_unanswered(
    answers: wiz.WizardAnswers, env_template: str
) -> None:
    out = wiz.render_env(answers, env_template)
    assert _env_value(out, "AUDIT_RETENTION_DAYS") is None
    assert "# AUDIT_RETENTION_DAYS=0" in out


def test_render_env_does_not_uncomment_other_example_lines(
    answers: wiz.WizardAnswers, env_template: str
) -> None:
    out = wiz.render_env(answers, env_template)
    # The commented APP_DB_URL example and the FABRIC_NAME prose stay comments.
    assert out.count("\nAPP_DB_URL=") == 1
    assert "# Example: FABRIC_NAME=myproject" in out


def test_render_section_7_fabric_touches_section_7_only(
    answers: wiz.WizardAnswers, agent_md: str
) -> None:
    out = wiz.render_section_7_fabric(answers, agent_md)
    section_6 = out.split("## 6. ")[1].split("## 7. ")[0]
    section_7 = out.split("## 7. ")[1].split("## 8. ")[0]
    assert "HippoDb fabric" in section_6 and "**per-user**" not in section_6
    assert "- **Fabric strategy:** **per-user** (set by `make init`)." in section_7
    # The template's wrapped continuation line goes with the bullet it belongs to.
    assert "  required** for authorization" not in section_7


def test_render_section_7_fabric_says_what_single_gives_up(
    answers: wiz.WizardAnswers, agent_md: str
) -> None:
    out = wiz.render_section_7_fabric(replace(answers, fabric_strategy="single"), agent_md)
    assert "No authorization, org chart or agents in this mode." in out


def test_render_section_10_retention_written_when_answered(
    answers: wiz.WizardAnswers, agent_md: str
) -> None:
    out = wiz.render_section_10_retention(replace(answers, audit_retention_days=365), agent_md)
    assert "- **Audit retention:** 365 days (set by `make init`;" in out
    assert "records older than 365 days are deleted" in out
    assert "TBD days" not in out
    zero = wiz.render_section_10_retention(replace(answers, audit_retention_days=0), agent_md)
    assert "every record is kept" in zero


def test_render_section_10_retention_unchanged_when_unanswered(
    answers: wiz.WizardAnswers, agent_md: str
) -> None:
    assert wiz.render_section_10_retention(answers, agent_md) == agent_md


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("365", 365), (" 0 ", 0), ("", None), ("seven years", None), ("-1", None)],
)
def test_parse_retention(raw: str, expected: int | None) -> None:
    assert wiz.parse_retention(raw) == expected


def test_closing_message_per_user_points_at_authz_grant(answers: wiz.WizardAnswers) -> None:
    msg = wiz.closing_message(answers)
    assert "make authz-grant EMAIL=" in msg
    assert "§10 → Roles and groups" in msg
    assert "Audit retention is still open" in msg
    answered = wiz.closing_message(replace(answers, audit_retention_days=90))
    assert "Audit retention is still open" not in answered


def test_closing_message_single_says_what_it_gives_up(answers: wiz.WizardAnswers) -> None:
    msg = wiz.closing_message(replace(answers, fabric_strategy="single"))
    assert "make authz-grant" not in msg
    assert "choose per-user" in msg


def test_decision_records_audit_retention(answers: wiz.WizardAnswers, decisions_md: str) -> None:
    out = wiz.append_decision(
        replace(answers, audit_retention_days=30), decisions_md, today="2026-10-06"
    )
    assert "audit_retention_days=30" in out


def test_prompt_with_every_default_is_a_per_user_project(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("builtins.input", _answer_by_prompt({}))
    got = wiz.prompt_answers()
    assert got.fabric_strategy == "per-user"
    assert len(got.jwt_secret) == 64
    assert got.audit_retention_days is None
    assert got.app_db_url.startswith("postgresql://")
    assert "authorization, the org chart and agents" in capsys.readouterr().out


def test_prompt_single_skips_database_secret_and_retention(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("builtins.input", _answer_by_prompt({"Fabric strategy": "single"}))
    got = wiz.prompt_answers()
    assert got.fabric_strategy == "single"
    assert got.jwt_secret == ""
    assert got.app_db_url == ""
    assert got.audit_retention_days is None


def test_apply_defaults_yield_a_per_user_env_with_a_real_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sources = {
        "ENV_EXAMPLE": (tmp_path / ".env.example", Path(wiz.ENV_EXAMPLE)),
        "ROLE_FILE": (tmp_path / "role.py", _FIXTURES / "role_py_template.py"),
        "AGENT_MD": (tmp_path / "AGENT.md", _FIXTURES / "agent_md_template.md"),
        "DECISIONS_MD": (tmp_path / "DECISIONS.md", _FIXTURES / "decisions_md_template.md"),
    }
    for name, (dst, src) in sources.items():
        dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        monkeypatch.setattr(wiz, name, dst)
    env_dst = tmp_path / ".env"
    monkeypatch.setattr(wiz, "ENV_FILE", env_dst)
    monkeypatch.setattr("builtins.input", _answer_by_prompt({"Audit retention": "2555"}))

    wiz.apply(wiz.prompt_answers())

    env = env_dst.read_text(encoding="utf-8")
    assert _env_value(env, "FABRIC_STRATEGY") == "per-user"
    secret = _env_value(env, "JWT_SECRET") or ""
    assert len(secret) == 64 and secret != wiz.DEFAULT_JWT_SECRET
    assert _env_value(env, "AUDIT_RETENTION_DAYS") == "2555"
    md = (tmp_path / "AGENT.md").read_text(encoding="utf-8")
    assert "fabric_strategy: per-user" in md
    assert "- **Audit retention:** 2555 days" in md
