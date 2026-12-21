# STATIC-ANALYSIS.md — Static code analysis protocol for Cradle agents

Static analysis is a **mandatory gate** between writing implementation code and
writing tests. It runs per sub-task, not per commit. Findings are fed back into
the generation loop rather than blocking outright; the loop self-corrects up to
three attempts before surfacing to the developer.

This document is the canonical reference. The protocol in `DEVELOPMENT-PLAN.md` → Step 3
is the authoritative workflow instruction; this doc covers the tool details.

---

## Tool stack

### Backend (Python — `backend/agent/`)

| Tool    | What it catches                                    | Mode            |
|---------|----------------------------------------------------|-----------------|
| `ruff`  | Style, unused imports, naming, common anti-patterns, cyclomatic complexity (`C90`, max 10) | auto-fix first  |
| `mypy`  | Type contract violations, wrong return types        | findings → loop |
| `bandit`| Security: injections, hardcoded secrets, unsafe I/O | findings → loop |

All three are installed as dev dependencies via `pyproject.toml`. Config lives in
`[tool.ruff]`, `[tool.mypy]`, and `[tool.bandit]` in `backend/pyproject.toml`. A function
over the complexity threshold is a `backend/CLAUDE.md` "Size thresholds" violation, not just
a lint nit — see that doc's "Handlers are top-level functions, not closures" section for the
most common way this gets tripped in FastAPI code.

### Frontend (TypeScript — `frontend/src/`)

| Tool     | What it catches                                       | Mode            |
|----------|-------------------------------------------------------|-----------------|
| `tsc`    | Type errors, missing props, wrong return shapes        | findings → loop |
| `eslint` | React hooks rules, dead code, TypeScript best practices | findings → loop |

ESLint config lives in `frontend/eslint.config.js`.

---

## The loop

Run this loop for **every sub-task**, immediately after the implementation code is
written and before tests are written.

### Backend

```
# Step 1 — auto-fix trivial issues silently (no LLM involvement needed)
backend/.venv/bin/ruff check --fix agent/<modified-files>

# Step 2 — collect remaining findings
backend/.venv/bin/ruff check agent/<modified-files>
backend/.venv/bin/mypy agent/<modified-files>
backend/.venv/bin/bandit -q agent/<modified-files>
```

On Windows the venv's tools are in `backend/.venv/Scripts/` (`ruff.exe`, `mypy.exe`,
`bandit.exe`); the commands are otherwise the same. Before committing, `make check`
(or `check.bat` from cmd) runs every gate across the whole codebase.

`<modified-files>` = only the Python files introduced or changed in this sub-task.
Do not run across the whole codebase — scope to the diff.

### Frontend

```
# TypeScript type check (whole project — tsc resolves cross-file types)
cd frontend && node_modules/.bin/tsc --noEmit

# ESLint on modified files
cd frontend && node_modules/.bin/eslint src/<modified-files>
```

---

## Loop decision logic

```
attempt = 1

loop:
  run ruff --fix          # silent auto-correct
  findings = ruff check + mypy + bandit   (backend)
            OR  tsc + eslint              (frontend)

  if findings == empty:
    ✅ clean — proceed to write tests
    break

  if attempt >= 3:
    ⛔ surface findings to developer — STOP
    Do not write tests. Do not continue to the next sub-task.
    Present findings in the format below and ask the dev how to proceed.
    break

  re-generate affected code with findings injected as context (see format below)
  attempt += 1
```

Cap is **3 total attempts** (1 original generation + 2 re-generations). After that,
a human decision is required. Infinite loops on ambiguous mypy errors are a known
failure mode — the cap prevents them.

---

## Findings format (context injection)

When feeding findings back into the generation loop, use this exact format so the
LLM gets unambiguous, line-precise instructions:

```
Static analysis — <file path>
────────────────────────────────────────────────────────
[mypy]   line 45  Argument 1 to "remember" expected "str", got "dict[str, Any]"
[mypy]   line 67  Return type declared as "None" but returning "str"
[ruff]   line 23  F841 — local variable `result` is assigned but never used
[bandit] line 89  B603 — subprocess call with shell=True

Fix these issues. Attempt <N> of 3.
```

Rules:
- One finding per line, prefixed with `[tool]`.
- Always include the line number.
- Always include the attempt counter.
- Do NOT include findings that ruff already auto-fixed — those are already gone.

---

## Convergence failure — what to do

If the loop reaches attempt 3 and findings remain, stop and present this to the
developer:

```
Static analysis did not converge after 3 attempts on <file>.
Remaining findings:
  [tool] line N: <message>
  ...

Options:
  1. Fix manually — I'll apply your instructions.
  2. Add a targeted suppression (e.g. `# noqa: F841`, `# type: ignore[return-value]`,
     `# nosec B603`) with a comment explaining why it's safe.
  3. Restructure the approach — I'll propose an alternative.
```

Never add a blanket suppression (`# noqa`, `# type: ignore` with no code) without
the developer's explicit approval. Suppressions with a code and an explanatory
comment are fine when the finding is a known false positive.

---

## What is NOT a blocker

- **Ruff auto-fixable issues** — ruff fixes these silently in step 1. They never
  reach the findings context.
- **mypy errors in third-party packages** — `ignore_missing_imports = true` in
  `pyproject.toml` already suppresses these.
- **bandit B101 (assert_used)** — skipped globally in `[tool.bandit]`; asserts
  are intentional in business logic.
- **bandit B104 (bind_all_interfaces)** — skipped globally; FastAPI dev bind is expected.
- **tsc errors in `node_modules/`** — covered by `skipLibCheck: true` in `tsconfig.json`.

If a finding feels wrong (false positive from a third-party type stub, a bandit
rule that doesn't apply to this code path), add a targeted suppression with a
comment and move on. Don't fight the tool; document why it's a non-issue.

---

## Tool invocation reference

All commands assume the current working directory is the repo root.

```bash
# Backend — ruff (auto-fix)
backend/.venv/bin/ruff check --fix backend/agent/<file>.py

# Backend — ruff (report remaining)
backend/.venv/bin/ruff check backend/agent/<file>.py

# Backend — mypy
backend/.venv/bin/mypy backend/agent/<file>.py

# Backend — bandit
backend/.venv/bin/bandit -q backend/agent/<file>.py

# Frontend — tsc
cd frontend && node_modules/.bin/tsc --noEmit

# Frontend — eslint
cd frontend && node_modules/.bin/eslint src/<file>.tsx

# Whole-project shortcuts (for reference — do not use these in the per-sub-task loop)
make lint       # ruff check agent tests scripts
make typecheck  # mypy agent
```

The per-sub-task loop uses **file-scoped** commands, not the whole-project shortcuts.
Running across the full codebase mid-task introduces noise from unrelated files.

---

## Configuration files

| Config             | Location                               |
|--------------------|----------------------------------------|
| ruff               | `backend/pyproject.toml` `[tool.ruff]` |
| mypy               | `backend/pyproject.toml` `[tool.mypy]` |
| bandit             | `backend/pyproject.toml` `[tool.bandit]` |
| eslint             | `frontend/eslint.config.js`            |
| tsc                | `frontend/tsconfig.json`               |

To adjust a rule across all agents built from this template, edit the config here
in the Cradle repo. Per-agent overrides are added to the same files after `make init`
copies them — do not modify the template files inside a downstream agent project.

---

## Adding new checks

To add a new automated check to the backend loop:

1. Confirm the tool is available in `backend/pyproject.toml` dev deps.
2. Add the invocation to the loop steps above (backend or frontend section).
3. Add the config to `pyproject.toml` or the appropriate config file.
4. Update this doc.

Do not add tools that require network access, a running database, or a running
server — static analysis must be runnable offline against source files only.
