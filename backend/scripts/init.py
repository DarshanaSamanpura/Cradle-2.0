"""Cradle init wizard.

Run: ``make init`` (which calls ``python backend/scripts/init.py``).

Asks the developer about their agent and fills:

- ``backend/.env``                (created from ``.env.example``; per-user
                                   projects get a random ``JWT_SECRET``)
- ``AGENT.md``                    (front-matter, §1 Identity, §7 Architecture,
                                   §10 audit retention, §14 Open questions)
- ``docs/decisions/DECISIONS.md`` (§13 Decisions log — lives here, not inside
                                   AGENT.md, so the BRD doesn't grow unbounded)
- ``backend/agent/role.py``       (PERSONA constant)
- ``docker-compose.dev.yml`` and ``docker-compose.yml`` (the compose project
  ``name:``, from the agent's name, so two projects on one machine never
  share a stack — the pilot's F34)

Design notes
------------

The wizard is **mostly pure functions** so the test suite can verify the
rendered output without a TTY. ``main()`` is the only function that reads
``input()``; everything else takes data and returns strings.

Idempotency: re-running prompts before overwriting non-default values.
The Decisions log entry is *appended*, never replaced, even on re-run —
that's a hard rule from CLAUDE.md (§13, backed by docs/decisions/DECISIONS.md,
is append-only).
"""

from __future__ import annotations

import argparse
import datetime as _dt
import re
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path

# ── Paths (resolved relative to this file) ──────────────────────────
HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
ROOT = BACKEND.parent
ENV_EXAMPLE = BACKEND / ".env.example"
ENV_FILE = BACKEND / ".env"
ROLE_FILE = BACKEND / "agent" / "role.py"
AGENT_MD = ROOT / "AGENT.md"
DECISIONS_MD = ROOT / "docs" / "decisions" / "DECISIONS.md"
#: Each compose file and the suffix its project name takes.
COMPOSE_FILES: tuple[tuple[Path, str], ...] = (
    (ROOT / "docker-compose.dev.yml", "-dev"),
    (ROOT / "docker-compose.yml", ""),
)


# ── Data class for wizard answers ───────────────────────────────────


@dataclass(frozen=True)
class WizardAnswers:
    """Captured answers from the wizard. Frozen so renderers are pure."""

    name: str
    domain: str
    one_line: str
    voice: str
    traits: tuple[str, ...]
    languages: tuple[str, ...]
    fabric_strategy: str  # "per-user" | "single"
    # Empty for single-fabric agents, which never open a database connection.
    app_db_url: str = ""
    # Per-user only: a fresh random secret for signing tokens. Never replaces
    # a secret already set in an existing .env (see render_env).
    jwt_secret: str = ""
    # Days the audit record is kept; None = not answered yet (stays 🔴 in
    # AGENT.md and AUDIT_RETENTION_DAYS is left alone). A client decision.
    audit_retention_days: int | None = None

    @property
    def hostname(self) -> str:
        return derive_hostname(self.name, self.domain)


# ── Pure helpers (deterministic, easily tested) ─────────────────────


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    """Lowercase + collapse non-alnum to '-'. Used for hostname segments."""
    return _SLUG_RE.sub("-", value.strip().lower()).strip("-")


def derive_hostname(name: str, domain: str) -> str:
    """``behaviol.<domain>.<name>`` — slugified, safe for use as a NATS subject
    segment if/when the agent ever joins a network.
    """
    return f"behaviol.{slugify(domain) or 'misc'}.{slugify(name) or 'agent'}"


_COMPOSE_NAME_RE = re.compile(r"^name:[^\r\n]*", re.MULTILINE)


def render_compose_name(answers: WizardAnswers, source: str, suffix: str) -> str:
    """Name the compose project after the agent: ``garage-desk-dev``.

    Every project starts from the same compose files, so a fixed name would be
    shared by all of them, and bringing one stack up would recreate another's
    containers (the pilot's F34). The hostname is not used: its dots are not
    allowed in a project name, and its ``behaviol.`` prefix is the same for
    everyone. Only the top-level ``name:`` line changes.
    """
    return _COMPOSE_NAME_RE.sub(f"name: {slugify(answers.name) or 'agent'}{suffix}", source, count=1)


# The placeholder JWT_SECRET shipped in .env.example. A .env still carrying it
# (or nothing) gets the wizard's fresh secret; any other value is the
# developer's and is kept.
DEFAULT_JWT_SECRET = "change-me-in-production"  # nosec B105 - the placeholder to detect, not a secret


def generate_jwt_secret() -> str:
    """64 hex characters (256 bits) from the OS's secure random source."""
    return secrets.token_hex(32)


def render_env(answers: WizardAnswers, template: str) -> str:
    """Fill ``.env.example`` placeholders with answer values.

    Only edits keys we know about; unknown lines pass through unchanged.
    ``AUDIT_RETENTION_DAYS`` ships commented out, so a commented
    ``# AUDIT_RETENTION_DAYS=`` line is set and uncommented when answered.
    ``JWT_SECRET`` is replaced only while it is empty or the shipped
    placeholder — a re-run never rotates a secret already in use.
    """
    overrides: dict[str, str] = {
        "AGENT_NAME": answers.name,
        "AGENT_HOSTNAME": answers.hostname,
        "AGENT_LANGUAGES": ",".join(answers.languages),
        "FABRIC_STRATEGY": answers.fabric_strategy,
        "APP_DB_URL": answers.app_db_url,
    }
    if answers.audit_retention_days is not None:
        overrides["AUDIT_RETENTION_DAYS"] = str(answers.audit_retention_days)
    uncomment = {"AUDIT_RETENTION_DAYS"}
    out_lines: list[str] = []
    for line in template.splitlines():
        stripped = line.lstrip()
        commented = stripped.startswith("#")
        body = stripped.lstrip("#").strip() if commented else stripped
        if "=" in body:
            key, _, value = body.partition("=")
            key = key.strip()
            if " " in key:
                out_lines.append(line)
                continue
            if key in overrides and (not commented or key in uncomment):
                out_lines.append(f"{key}={overrides[key]}")
                continue
            if (
                key == "JWT_SECRET"
                and not commented
                and answers.jwt_secret
                and value.strip() in ("", DEFAULT_JWT_SECRET)
            ):
                out_lines.append(f"JWT_SECRET={answers.jwt_secret}")
                continue
        out_lines.append(line)
    return "\n".join(out_lines) + "\n"


# Match the start of the PERSONA = Persona(...) literal. Locating the END
# is done by a paren counter (_persona_block_span) rather than a regex
# because the body legitimately contains nested parens — non-empty
# ``traits=('a', 'b')`` includes a closing ``)`` mid-literal. A naive
# ``[^)]*`` truncates the match there and leaves orphan lines behind on
# substitution. This bug shipped in an earlier version of this wizard and
# was caught during end-to-end testing.
_PERSONA_START_RE = re.compile(r"PERSONA\s*=\s*Persona\(")


def _persona_block_span(source: str) -> tuple[int, int] | None:
    """Return (start, end) char offsets of the full PERSONA literal, or None.

    Scans forward from the opening ``Persona(`` and counts paren depth
    until it returns to zero, so nested parens (tuples, function calls)
    inside the literal don't truncate the match.
    """
    m = _PERSONA_START_RE.search(source)
    if m is None:
        return None
    start = m.start()
    i = m.end()         # position just after the opening "("
    depth = 1
    while i < len(source) and depth > 0:
        c = source[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        i += 1
    if depth != 0:
        return None     # unbalanced source — treat as not-found
    return (start, i)   # source[start:i] is the full literal incl. outer parens


def render_role_persona(answers: WizardAnswers, source: str) -> str:
    """Replace the PERSONA(...) literal in role.py with values from answers."""
    traits_repr = repr(answers.traits) if answers.traits else "()"
    langs_repr = repr(answers.languages)
    new_block = (
        "PERSONA = Persona(\n"
        f"    name={answers.name!r},\n"
        f"    one_line={answers.one_line!r},\n"
        f"    voice={answers.voice!r},\n"
        f"    traits={traits_repr},\n"
        f"    languages={langs_repr},\n"
        ")"
    )
    span = _persona_block_span(source)
    if span is None:
        raise ValueError("Could not locate PERSONA block in role.py")
    start, end = span
    return source[:start] + new_block + source[end:]


# Front-matter at top of AGENT.md is between two "---" lines
_FRONT_MATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


# ── Locked-BRD guard ─────────────────────────────────────────────────
#
# Bug fix: the wizard used to overwrite AGENT.md/role.py/.env/DECISIONS.md
# unconditionally on every run, with no read-before-write check anywhere —
# including force-setting brd_status back to "drafted" even when a prior
# session had already locked the BRD. That silently clobbered the agreed
# BRD the moment someone re-ran `make init` (e.g. to pick up an unrelated
# .env change). The guard below refuses that unless the dev explicitly
# passes --force.


class LockedBRDError(RuntimeError):
    """Raised by ``apply()`` when AGENT.md is locked and ``--force`` wasn't passed.

    A locked BRD is the source of truth (CLAUDE.md's BRD workflow) — only a
    deliberate, confirmed AGENT.md diff should change it, never a wizard re-run.
    """


LOCKED_REFUSAL_MESSAGE = (
    "\n"
    "  ✗ AGENT.md is already locked (brd_status: locked).\n"
    "\n"
    "  Re-running the init wizard would overwrite the agreed BRD — \xa7 section\n"
    "  bodies, role.py's PERSONA, and the brd_status field itself — with\n"
    "  generic wizard scaffolding. Nothing was written.\n"
    "\n"
    "  Pass --force if you really mean to discard the locked BRD and start\n"
    "  over (this clobbers AGENT.md, role.py, .env, and DECISIONS.md).\n"
)

FORCE_OVERWRITE_WARNING = (
    "\n"
    "  ⚠ --force passed: overwriting a LOCKED AGENT.md. This discards the\n"
    "  agreed BRD's section bodies, role.py's PERSONA, and resets brd_status\n"
    "  to 'drafted'. Proceeding anyway.\n"
)


def existing_brd_status(agent_md_path: Path) -> str | None:
    """Read ``brd_status`` from an on-disk AGENT.md, if any.

    Returns ``None`` when the file doesn't exist yet (nothing to guard —
    the pristine/first-run case) or its front-matter can't be parsed
    (also treated as pristine; a malformed file isn't this guard's job to
    diagnose).
    """
    if not agent_md_path.exists():
        return None
    content = agent_md_path.read_text(encoding="utf-8")
    m = _FRONT_MATTER_RE.match(content)
    if not m:
        return None
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == "brd_status":
            # Front-matter values may carry a trailing "# comment" (see the
            # AGENT.md template) — strip it so callers compare against the
            # bare status token, not "pristine              # ...".
            return value.split("#", 1)[0].strip()
    return None


def check_lock_guard(status: str | None, force: bool) -> tuple[bool, str | None]:
    """Decide whether the wizard may write, given the current on-disk
    ``brd_status`` and whether ``--force`` was passed.

    Returns ``(allowed, message)``. For the common pristine/drafted path
    (``status`` is ``None``, ``"pristine"``, or ``"drafted"``) this is
    always ``(True, None)`` — unaffected, no message. When ``status`` is
    ``"locked"``: ``(False, LOCKED_REFUSAL_MESSAGE)`` unless ``force`` is
    set, in which case ``(True, FORCE_OVERWRITE_WARNING)``.
    """
    if status != "locked":
        return True, None
    if not force:
        return False, LOCKED_REFUSAL_MESSAGE
    return True, FORCE_OVERWRITE_WARNING


def render_front_matter(answers: WizardAnswers, content: str) -> str:
    """Update front-matter values; preserve unknown keys.

    Sets ``brd_status: drafted`` — the wizard has filled mechanical fields
    but the deep BRD interview hasn't happened yet. Claude Code reads this
    flag on session start to decide whether to run the interview protocol
    or proceed with normal BRD workflow.
    """
    today = _dt.date.today().isoformat()
    overrides: dict[str, str] = {
        "agent_name": answers.name,
        "agent_hostname": answers.hostname,
        "fabric_strategy": answers.fabric_strategy,
        "languages": "[" + ", ".join(answers.languages) + "]",
        "brd_status": "drafted",
        "last_updated": today,
    }
    m = _FRONT_MATTER_RE.match(content)
    if not m:
        raise ValueError("AGENT.md front-matter not found at file head")
    body = m.group(1)
    new_lines: list[str] = []
    seen: set[str] = set()
    for line in body.splitlines():
        if ":" in line:
            key, _, _ = line.partition(":")
            key = key.strip()
            if key in overrides:
                new_lines.append(f"{key}: {overrides[key]}")
                seen.add(key)
                continue
        new_lines.append(line)
    # Append any keys that weren't already present
    for key, value in overrides.items():
        if key not in seen:
            new_lines.append(f"{key}: {value}")
    new_front = "---\n" + "\n".join(new_lines) + "\n---\n"
    return new_front + content[m.end() :]


def render_section_1_identity(answers: WizardAnswers, content: str) -> str:
    """Rewrite §1 Identity body and flip status to 🟢 [LOCKED]."""
    section_re = re.compile(r"(## 1\. Identity\n)(.*?)(\n## 2\.)", re.DOTALL)
    m = section_re.search(content)
    if not m:
        raise ValueError("AGENT.md §1 Identity section not found")
    traits_str = ", ".join(answers.traits) if answers.traits else "TBD"
    new_body = (
        "\n**Status:** 🟢 `[LOCKED]`\n"
        "\n"
        "The **product's** identity: its name, and the voice its agents share. Each agent's\n"
        "own identity is its seat — title and job — in §3 → Organization and agents.\n"
        "\n"
        f"- **Product name:** {answers.name}\n"
        f"- **Hostname:** `{answers.hostname}`\n"
        f"- **One-line:** \"{answers.one_line}\"\n"
        f"- **Voice / tone:** {answers.voice}\n"
        f"- **Personality traits:** {traits_str}\n"
        f"- **Languages:** `{', '.join(answers.languages)}` (matches user per-message)\n"
        "\n"
        "> **Claude Code:** When you edit this section, reflect changes into\n"
        "> `backend/agent/role.py` PERSONA in the same commit.\n"
    )
    return content[: m.start(2)] + new_body + content[m.end(2) :]


_SECTION_7_RE = re.compile(r"^## 7\. [^\n]*\n(.*?)(?=^## 8\. )", re.DOTALL | re.MULTILINE)
# The bullet plus its indented continuation lines (the template wraps it).
_FABRIC_BULLET_RE = re.compile(r"^- \*\*Fabric strategy:\*\*[^\n]*(?:\n  [^\n]*)*", re.MULTILINE)


def render_section_7_fabric(answers: WizardAnswers, content: str) -> str:
    """Update the §7 fabric-strategy bullet. Status stays 🟡 — auth/storage are
    still open until the dev has the conversation with Claude Code.

    Scoped to §7: §6 Memory model has a bullet of the same name, which an
    unscoped match used to overwrite instead.
    """
    section = _SECTION_7_RE.search(content)
    if not section:
        return content
    body = section.group(1)
    bullet = _FABRIC_BULLET_RE.search(body)
    if not bullet:
        return content
    note = (
        " Authorization, the org chart and agents need it."
        if answers.fabric_strategy == "per-user"
        else " No authorization, org chart or agents in this mode."
    )
    line = f"- **Fabric strategy:** **{answers.fabric_strategy}** (set by `make init`).{note}"
    new_body = body[: bullet.start()] + line + body[bullet.end() :]
    return content[: section.start(1)] + new_body + content[section.end(1) :]


_RETENTION_RE = re.compile(r"^- \*\*Audit retention:\*\*[^\n]*(?:\n  [^\n]*)*", re.MULTILINE)


def render_section_10_retention(answers: WizardAnswers, content: str) -> str:
    """Write the answered audit retention into §10. Unanswered: unchanged."""
    days = answers.audit_retention_days
    if days is None or not _RETENTION_RE.search(content):
        return content
    kept = "every record is kept" if days == 0 else f"records older than {days} days are deleted"
    line = (
        f"- **Audit retention:** {days} days (set by `make init`; {kept}) — "
        "`AUDIT_RETENTION_DAYS`. Confirm it with the client."
    )
    return _RETENTION_RE.sub(lambda _m: line, content, count=1)


_DECISIONS_TABLE_RE = re.compile(
    r"(\| # \| Date \| Decision \| Rationale \| Supersedes \|\n"
    r"\|---\|------\|----------\|-----------\|------------\|\n)"
    r"(.*?)(\n\n|---\n)",
    re.DOTALL,
)


def append_decision(answers: WizardAnswers, content: str, today: str | None = None) -> str:
    """Append an init-wizard decision to docs/decisions/DECISIONS.md (§13's
    backing file). Append-only — never deletes prior rows.

    On first run, replaces the seed placeholder row (still numbered 1).
    On re-run, appends a new row with the next available number.
    """
    today = today or _dt.date.today().isoformat()
    m = _DECISIONS_TABLE_RE.search(content)
    if not m:
        return content
    existing_rows = m.group(2).rstrip()
    rationale = (
        f"`make init` ran with fabric_strategy={answers.fabric_strategy}, "
        f"hostname={answers.hostname}"
    )
    if answers.audit_retention_days is not None:
        rationale += f", audit_retention_days={answers.audit_retention_days}"

    if "First entry" in existing_rows:
        # First run: replace seed placeholder, keep numbering at 1.
        replacement = (
            f"| 1 | {today} | Initialized via Cradle wizard | {rationale} | — |"
        )
        existing_rows = re.sub(
            r"\|\s*1\s*\|\s*TBD\s*\|\s*Initialized via Cradle wizard\s*\|\s*First entry\s*\|\s*—\s*\|",
            replacement,
            existing_rows,
            count=1,
        )
    else:
        # Re-run: append a new row with the next available number.
        nums = re.findall(r"^\|\s*(\d+)\s*\|", existing_rows, re.MULTILINE)
        next_num = max((int(n) for n in nums), default=0) + 1
        new_row = (
            f"| {next_num} | {today} | Initialized via Cradle wizard | {rationale} | — |"
        )
        existing_rows = existing_rows + "\n" + new_row

    new_section = m.group(1) + existing_rows + m.group(3)
    return content[: m.start()] + new_section + content[m.end() :]


def resolve_q1(answers: WizardAnswers, content: str, today: str | None = None) -> str:
    """Mark Q1 (fabric strategy) resolved in §14, leaving the cross-ref."""
    today = today or _dt.date.today().isoformat()
    line_re = re.compile(r"(\| Q1 \| .*? \|) 🔴 (\| Yes .*?\|)")
    return line_re.sub(
        rf"\1 ✅ resolved {today} → see Decision 1 \2", content, count=1
    )


def update_agent_md(answers: WizardAnswers, content: str, today: str | None = None) -> str:
    """Apply all AGENT.md edits in one pass. Pure function.

    Does not touch the Decisions log — that's docs/decisions/DECISIONS.md now,
    written separately in ``apply()`` via ``append_decision``.
    """
    content = render_front_matter(answers, content)
    content = render_section_1_identity(answers, content)
    content = render_section_7_fabric(answers, content)
    content = render_section_10_retention(answers, content)
    content = resolve_q1(answers, content, today=today)
    return content


def closing_message(answers: WizardAnswers) -> str:
    """What the wizard prints after writing files: the next steps."""
    lines = ["", "  Done. Next steps:", ""]
    if answers.fabric_strategy == "per-user":
        lines += [
            "  1. Open the project in Claude Code; it reads AGENT.md and runs the",
            "     BRD interview, including the org chart, agents and roles.",
            "  2. Once the backend runs and you have registered, appoint yourself",
            "     the first administrator:",
            "         make authz-grant EMAIL=you@example.com",
            "  3. Then create the role groups in AGENT.md §10 → Roles and groups.",
        ]
        if answers.audit_retention_days is None:
            lines += [
                "",
                "  Audit retention is still open (AGENT.md §10): ask the client how",
                "  many days the audit record must be kept.",
            ]
    else:
        lines += [
            "  1. Open the project in Claude Code; it reads AGENT.md and walks you",
            "     through the remaining 🔴 Open Questions.",
            "",
            "  Single-fabric mode has no accounts, authorization, org chart or",
            "  agents. Re-run `make init` and choose per-user if you need them.",
        ]
    return "\n".join(lines) + "\n"


# ── Interactive prompt (the only I/O-heavy code path) ───────────────


def _ask(prompt: str, default: str = "") -> str:  # pragma: no cover - I/O
    suffix = f" [{default}]" if default else ""
    raw = input(f"  {prompt}{suffix}: ").strip()
    return raw or default


def default_one_line(name: str) -> str:
    """Default suggested one-liner shown to the dev while prompting.

    Uses the user-facing "Hipo Agent" brand — never "HippoDb agent", which
    is Cradle's internal engine name. See root CLAUDE.md's naming rule:
    "The user-facing brand is 'Hipo Agent' ... Don't say 'Cradle agent' to
    a human." The same distinction applies to "HippoDb agent".
    """
    return f"I am {name}, a Hipo Agent."


def parse_retention(raw: str) -> int | None:
    """A whole number of days >= 0, or None when blank or not a number."""
    raw = raw.strip()
    if not raw.isdigit():
        return None
    return int(raw)


def prompt_answers() -> WizardAnswers:  # pragma: no cover - I/O
    """Interactive prompt. Excluded from coverage; tested via render functions."""
    print("\n  Cradle init wizard — declare your agent\n")
    name = _ask("Product name — what people call it (e.g. Garage Desk)") or "Acorn"
    domain = _ask("Domain (e.g. finance, astro, life)") or "misc"
    one_line = _ask(
        'One-line ("I am X who helps Y do Z")',
        default_one_line(name),
    )
    voice = _ask("Voice (e.g. warm + competent)", "warm + competent")
    traits_raw = _ask("Personality traits (comma-separated)", "thoughtful, precise, kind")
    traits = tuple(t.strip() for t in traits_raw.split(",") if t.strip())
    langs_raw = _ask("Languages (comma-separated, e.g. en,fr,si)", "en")
    languages = tuple(t.strip() for t in langs_raw.split(",") if t.strip())
    print()
    print("  Per-user mode gives every person an account and their own memory, and")
    print("  is what authorization, the org chart and agents run on. Single-fabric")
    print("  is one shared memory with no accounts — only for a single-user tool.")
    print()
    fabric_raw = _ask("Fabric strategy: per-user | single", "per-user")
    fabric = "single" if fabric_raw.strip().lower().startswith("s") else "per-user"

    # Asked only for per-user agents: single-fabric mounts no auth routes and
    # never opens a connection, so there is nothing to answer for. PostgreSQL has
    # no zero-config local default the way the old SQLite file did, which is why
    # this became a question at all.
    #
    # The offered default is the docker-compose.dev.yml service name. It is safe
    # precisely because `postgres` resolves only inside that compose network —
    # accepted by mistake it fails to resolve, rather than quietly connecting to
    # whatever is listening on the host.
    app_db_url = ""
    if fabric == "per-user":
        print()
        print("  Per-user mode keeps accounts in PostgreSQL. Blank is fine — the")
        print("  backend then refuses to start until APP_DB_URL is set in .env.")
        print()
        app_db_url = _ask(
            "PostgreSQL URL (postgresql://user:pass@host:5432/dbname)",
            "postgresql://cradle:cradle@postgres:5432/cradle_agent",
        )

    jwt_secret = ""  # nosec B105 - empty until generated below
    audit_retention_days: int | None = None
    if fabric == "per-user":
        jwt_secret = generate_jwt_secret()
        print()
        print("  Audit retention: how many days must the record of who did what be")
        print("  kept? It is your client's decision (often a regulator's). 0 keeps")
        print("  everything. Leave blank if you don't know yet.")
        print()
        audit_retention_days = parse_retention(_ask("Audit retention in days", ""))

    return WizardAnswers(
        name=name,
        domain=domain,
        one_line=one_line,
        voice=voice,
        traits=traits,
        languages=languages,
        fabric_strategy=fabric,
        app_db_url=app_db_url,
        jwt_secret=jwt_secret,
        audit_retention_days=audit_retention_days,
    )


def apply(answers: WizardAnswers, *, force: bool = False) -> list[str]:
    """Apply answers to disk. Returns the list of paths written.

    .env is always written, but when the file already exists it is used as the
    template so only AGENT_NAME, AGENT_HOSTNAME, and AGENT_LANGUAGES are
    updated — secrets and local overrides in the existing file are preserved.

    Raises ``LockedBRDError`` (no files touched) when an on-disk AGENT.md is
    already ``brd_status: locked`` and ``force`` is False — see the
    "Locked-BRD guard" section above. Pristine/drafted projects, and the
    common case where AGENT.md doesn't exist yet, are unaffected.
    """
    allowed, message = check_lock_guard(existing_brd_status(AGENT_MD), force)
    if not allowed:
        raise LockedBRDError(message or LOCKED_REFUSAL_MESSAGE)
    if message:
        print(message)

    written: list[str] = []

    if ENV_FILE.exists():
        env_template = ENV_FILE.read_text(encoding="utf-8")
    else:
        if not ENV_EXAMPLE.exists():
            raise FileNotFoundError(f"Missing template: {ENV_EXAMPLE}")
        env_template = ENV_EXAMPLE.read_text(encoding="utf-8")
    ENV_FILE.write_text(render_env(answers, env_template), encoding="utf-8")
    written.append(str(ENV_FILE))

    role_src = ROLE_FILE.read_text(encoding="utf-8")
    ROLE_FILE.write_text(render_role_persona(answers, role_src), encoding="utf-8")
    written.append(str(ROLE_FILE))

    md = AGENT_MD.read_text(encoding="utf-8")
    AGENT_MD.write_text(update_agent_md(answers, md), encoding="utf-8")
    written.append(str(AGENT_MD))

    decisions_src = DECISIONS_MD.read_text(encoding="utf-8")
    DECISIONS_MD.write_text(append_decision(answers, decisions_src), encoding="utf-8")
    written.append(str(DECISIONS_MD))

    for compose, suffix in COMPOSE_FILES:
        if compose.exists():
            text = compose.read_text(encoding="utf-8")
            compose.write_text(render_compose_name(answers, text, suffix), encoding="utf-8")
            written.append(str(compose))

    return written


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:  # pragma: no cover - I/O
    parser = argparse.ArgumentParser(description="Cradle init wizard")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an already-locked AGENT.md/role.py (dangerous — discards the BRD).",
    )
    return parser.parse_args(argv)


def _utf8_output() -> None:
    """Symbols such as ✓ ✗ → crash a cp1252 Windows console; write UTF-8 instead."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None and (stream.encoding or "").lower() != "utf-8":
            reconfigure(encoding="utf-8", errors="replace")


def main() -> int:  # pragma: no cover - I/O orchestration
    _utf8_output()
    args = _parse_args()

    # Check the lock guard before prompting so a refusal doesn't waste the
    # dev's time answering questions first. apply() re-checks this itself
    # (it's the actual writer, and the source of truth for the guard) —
    # this early check is purely a UX nicety.
    status = existing_brd_status(AGENT_MD)
    allowed, message = check_lock_guard(status, args.force)
    if not allowed:
        print(message or LOCKED_REFUSAL_MESSAGE)
        return 1

    answers = prompt_answers()
    print("\n  Writing files...")
    try:
        written = apply(answers, force=args.force)
    except LockedBRDError as exc:
        print(str(exc))
        return 1
    for path in written:
        print(f"    ✓ {path}")
    print(closing_message(answers))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
