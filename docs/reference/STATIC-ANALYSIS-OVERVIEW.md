# Static Code Analysis — Feature Overview

This document explains the static analysis system integrated into the Cradle
platform. For the operational protocol that Claude Code follows during development
(commands, loop logic, findings format), see `docs/protocols/STATIC-ANALYSIS.md`.

---

## What it is

Static code analysis examines source code **without running it**. It reads the
code structurally — checking types, style, security patterns, and common mistakes
— and reports findings before any tests are run or the app is started. In Cradle,
it is wired into the development loop as a mandatory gate between writing code and
writing tests.

Every Hipo Agent built from this template inherits the analysis stack automatically
— no per-agent setup needed.

---

## What it does

Two stacks run depending on what was changed.

### Backend (Python)

| Tool | Role |
|------|------|
| **ruff** | Style enforcer and auto-fixer. Catches unused imports, naming issues, deprecated patterns, common anti-patterns, and overly-complex functions (mccabe cyclomatic complexity, max 10). Fixes trivial issues silently without developer input. |
| **mypy** | Type checker. Catches type contract violations — wrong argument types, missing return values, incompatible assignments — before they reach tests or production. |
| **bandit** | Security scanner. Flags injection risks, hardcoded secrets, unsafe subprocess calls, and other OWASP-class issues at the source level. |

### Frontend (TypeScript)

| Tool | Role |
|------|------|
| **tsc** | TypeScript compiler in type-check mode. Catches missing props, wrong return shapes, and cross-file type mismatches. |
| **eslint** | Linter with React Hooks rules and TypeScript best practices. Flags hook dependency issues, dead code, and unsafe patterns. |

### The self-correcting loop

Analysis does not block generation outright. Instead, findings are fed back into
the generation cycle as structured context and the code is re-generated with the
issues highlighted. This repeats up to three attempts. If findings remain after
three passes, they are surfaced to the developer for a human decision.

```
write code → analyse → findings? → re-generate with findings → analyse again
                ↓ clean                              ↓ still failing after 3×
            write tests                      surface to developer
```

---

## What it improves

**Type safety.** mypy catches wrong types before tests can mask them. A function
that returns `None` when the caller expects a `str` fails static analysis on the
first pass, not silently in a user-facing bug later.

**Security posture.** bandit prevents a class of vulnerabilities from ever being
committed — hardcoded credentials, shell injection via `subprocess`, insecure
temporary file usage. These are trivially missed in code review and expensive to
fix after deployment.

**Code hygiene.** ruff's auto-fix removes dead imports, normalises formatting, and
applies modern Python idioms (e.g. `X | Y` instead of `Union[X, Y]`) without any
developer effort. The codebase stays clean as it grows.

**Structural discipline.** ruff's complexity check flags a function doing too many
things (too many branches/loops) before it's merged, rather than after it's grown
into a maintenance problem. This is what backs `backend/CLAUDE.md`'s file/function
size discipline with an actual enforced gate instead of a convention nobody checks.

**Test reliability.** Because analysis runs before tests are written, tests are
written against already-corrected code. This eliminates a class of tests that pass
because they test the wrong thing.

**React correctness.** The eslint hooks plugin catches missing `useEffect`
dependencies and rules-of-hooks violations that the TypeScript compiler cannot see.
These are a frequent source of subtle UI bugs.

---

## Where output goes

Static analysis tools write entirely to the **terminal (stdout/stderr)**. There are
no persistent log files created anywhere in the project.

| Context | Where output appears |
|---------|----------------------|
| During development (Claude Code loop) | Claude Code's terminal session |
| Manual run (`make lint`, `make typecheck`) | Terminal — scrollback only |
| `make audit` hardening check | Terminal — exits 0 (pass) or 1 (fail) with failure details |
| CI (if wired) | CI job log |

If you want to capture output for later review, pipe it:

```bash
# Backend
backend/.venv/bin/ruff check backend/agent/ 2>&1 | tee analysis.log
backend/.venv/bin/mypy backend/agent/       2>&1 | tee -a analysis.log

# make audit
make audit 2>&1 | tee audit.log
```

These log files are not tracked by git (add them to `.gitignore` if you create them
regularly).

---

## Where changes are tracked

Static analysis does not write a changelog of its own. Changes that result from it
are tracked in two places.

**Source files.** ruff's auto-fixes are applied directly to the source files. The
diff appears in `git diff` alongside the rest of the implementation change. All
analysis-driven corrections are part of the normal commit.

**Git history.** Every commit that follows the Cradle workflow contains analysis-clean
code by definition. The commit message explains the WHY of the change; the diff
shows the WHAT, including any analysis corrections. There is no separate "analysis
log" commit — corrections are bundled with the code that triggered them.

**`make audit` findings.** The hardening audit (`backend/scripts/audit_hardening.py`)
checks platform-level mandates (SSE chat-stream patterns, auth coverage, LLM routing
wiring). When it fails it prints the specific mandate and file. Fixing it produces
a commit that documents what was missing and what was done. See
`docs/protocols/HARDENING-TASKS.md` for the full mandate list.

---

## Configuration

All settings live in version-controlled files — no per-developer config needed.

| Tool | Config location |
|------|----------------|
| ruff | `backend/pyproject.toml` → `[tool.ruff]` |
| mypy | `backend/pyproject.toml` → `[tool.mypy]` |
| bandit | `backend/pyproject.toml` → `[tool.bandit]` |
| eslint | `frontend/eslint.config.js` |
| tsc | `frontend/tsconfig.json` |

To suppress a specific finding that is a known false positive, add a targeted
inline suppression with a comment explaining why:

```python
result = subprocess.run(cmd)  # nosec B603 — cmd is a hardcoded list, no user input
x: int = get_value()          # type: ignore[assignment] — third-party stub is wrong
```

Blanket suppressions (`# noqa`, `# type: ignore` with no code) are not permitted
without explicit developer approval.
