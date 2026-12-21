# The development phase — the plan, and building it

Read this when `brd_status: locked` and the developer says it is time to build, and keep
it in context while a `DEVELOPMENT_PLAN.md` is being worked through.

## Development phase — after the BRD is locked

When `brd_status: locked` and the dev signals it's time to start
building (*"let's build"*, *"start coding"*, *"begin implementation"*,
or simply naming the first feature), **don't dive into code**. Produce
a development plan first, get sign-off, then execute it in order with
a commit per major task.

### Step 1 — Read AGENT.md and produce `DEVELOPMENT_PLAN.md`

Copy `docs/templates/development-plan-template.md` to
`DEVELOPMENT_PLAN.md` at the repo root and fill it in.

Source the plan from **AGENT.md §5 (Capabilities), §11 (Integrations),
and §12 (Phase 1 roadmap)** — never invent capabilities that aren't
locked in the BRD. If §12 is vague, that's a 🔴 in §14 to surface
*before* writing the plan, not after.

**A per-user project's Phase 1 plan always contains the template's
`(mandatory)` major tasks**, after the domain work they depend on: Roles
and groups (§10), Organization and agents (§3 — the org template,
`make org-import`, each agent seat set up), Agent runtime (§7 → Models),
Screens (§8 — workflows 05 and 06, including the chart editor and setting
up an agent by conversation), and Post-implementation hardening last. Copy
them from the template; drop one only where AGENT.md says it does not
apply, and list the drop under "Out of scope". Without them a project has
an authorization framework and virtual employees that nothing configures.

A good plan has:

- **3–7 major tasks per phase.** More than 7 → you're treating
  sub-tasks as majors. Fewer than 3 → you've rolled distinct concerns
  into one major. Both are smells.
- **Major tasks ordered so each unblocks the next.** Ingest before
  query; auth before per-user views; schema before tools that query
  it. If two tasks are genuinely independent, list them adjacent but
  note that order is flexible.
- **Sub-tasks at file/module granularity** (3–7 per major task).
  Not "build the dashboard" — *"add `/api/dashboard/summary` endpoint
  returning the 4 cards in `frontend/src/pages/Dashboard.tsx`"*.
- **A "Done when..." sentence per major task.** Specific enough that
  status changes from 🟡 to 🟢 without ambiguity. *"Uploading a real
  BLITZ XLSX populates SQLite and a smoke query returns rows"* —
  good. *"Ingest works"* — not good.
- **Estimated commits** per major task. Default to 1. A major task
  needing 4+ commits is probably two majors fused.

The plan does **not** track commit hashes per task — those live in
`git log` and the rendered status report Claude Code emits per commit
(below). Trying to record the hash in the plan creates a chicken-and-
egg problem ("never amend" + "hash only exists post-commit"); keeping
the plan hash-free avoids it entirely. The plan tracks *what's left*;
the rendered status report tracks *what happened*.

### From BRD to authorization — include it in the plan

A project's `AGENT.md` usually arrives from **Luthen Analyst**, the client-facing BA agent,
once the client has approved it — it replaces Cradle's skeleton wholesale. It is written in
the client's terms, not the framework's, so the plan must translate it. Cradle's
authorization framework (`docs/reference/AUTHORIZATION.md`) needs these inputs, and the BRD
is where they come from:

| The BRD says (section) | Becomes in the framework |
|---|---|
| An action a user or the agent can take (§5) | A capability: `@requires("<resource>:<action>", risk=...)` on a service function or tool |
| Kinds of user and what each may do (§3, §10 Access & visibility) | Groups and the capabilities they grant |
| Fields hidden from some users (§10) | Column restrictions (`denied_columns`) on the group or principal |
| Records visible only to some (§10) | Row restrictions (`row_predicate`) |
| Several organisations whose data must never mix (§10 → `**Tenancy:** multi`) | Tenancy: each tenant's first administrator placed with `make authz-grant TENANT=…`, everyone else invited by email; **the project verifies emails** and installs `tenancy.install_email_verifier` — `make audit` Task 11 fails without it (`AUTHORIZATION.md` §3). A vendor needing access gets an account inside each tenant, never a cross-tenant one |
| How long actions must be traceable (§10 Audit logging) | Audit retention for `audit_log`, and each capability's `audit_fields` |
| Actions the agent must never take (§10 Hard gates) | Risk classes — `irreversible` / `external` — and, where absolute, no grant at all |
| The starting org chart (§3 → Organization and agents) | A project org template, `backend/agent/org_templates/<project>.json`, imported once at first run; each position granted the groups in its row |
| Agent seats — job, triggers, delegations, limits, budget (§3 → Organization and agents) | Agent seats beneath their supervisor, set up through the setup conversation and confirmed by a person: delegations, conditions, budgets, event subscriptions |
| Who may change the chart and agents (§10 → Change policy) | Which positions' groups hold the `org_*` and `org_agent:*` capabilities; a ceiling the framework cannot express is a 🔴, not invented code |

Rules for the plan:

- **Every §5 capability becomes a declared capability** with a risk class chosen from what it
  does, not what it is called; `make audit` Task 9d checks the floor.
- **Groups are data, not code.** The plan includes creating each role's group — through the
  admin endpoints (`/api/admin/groups`, after `make authz-grant` appoints the first
  administrator) or an idempotent project script — and keeps the role → group →
  capabilities mapping in `AGENT.md` §10 → Roles and groups so it is reviewable with the BRD.
- **The chart is data too.** The plan generates the project org template from §3 →
  Organization and agents and imports it once; after that the database is the live chart.
- **A question the BRD leaves unanswered is a 🔴 in §14, not a guess.** Who may see salaries,
  or how long records are kept, is the client's decision; surface it to the developer to take
  back through the BA rather than inventing a default.

The questions the BA needs to ask for this are in `docs/guides/BRD-AUTHORIZATION-QUESTIONS.md` —
the note shared with Luthen Analyst's maintainers.

### Mandatory final major task — Post-implementation hardening

**The Phase 1 development plan must end with one final major task called
"Post-implementation hardening".** It is a one-time gate before the first
`make dev`. It does not repeat in subsequent phases. It has three fixed
sub-tasks, in this order:

1. **Apply hardening tasks:**

   a. **Tasks 1–3 and 5–11 (automated):** run `make audit` (or
      `python backend/scripts/audit_hardening.py`). The script scans
      the codebase and reports every mandate that is not satisfied —
      including Task 9 (authorization), Task 10 (frontend
      conformance) and Task 11 (a multi-tenant project verifies
      invited emails) — and prints agent-runtime notes, which AGENT.md
      §7 → Models must explain. Fix each failure and re-run until the
      script exits clean.

   b. **Task 4 (manual):** follow the Docker dev reconciliation
      checklist in `docs/protocols/HARDENING-TASKS.md`. This step cannot be
      automated — it requires reading the agent's actual service
      topology and running the stack.

2. **Verify HippoDb logging** — read `docs/protocols/LOGGING.md` in full and
   audit every module that touches `HippoClient`. Every call site must
   have `log_req`/`log_res` wrappers and every `except` block must call
   `log.exception`. This is a second pass on top of the per-task logging
   check in Step 3 — it catches anything that slipped through.

3. **Smoke-test the full stack** — run `make dev`, open the browser,
   send a message, verify the chat stream responds on the first attempt
   (no refresh needed), then navigate away mid-stream and confirm the
   rest of the UI is not frozen. Both checks must pass before this
   major task is marked 🟢.

"Done when...": the chat stream works on first `make dev`, all applicable
hardening tasks in `docs/protocols/HARDENING-TASKS.md` are covered by tests, and
every HippoDb call site has logging.

### Step 2 — Get the dev's sign-off on the plan

Show the dev `DEVELOPMENT_PLAN.md` and explicitly ask for confirmation
of (a) the order, (b) the major-task decomposition, (c) the
acceptance criteria. **Don't start work until they sign off.** The
plan is a contract — surprises later are expensive.

If the dev pushes back on a major task ("this should come last", "this
should be split", "this isn't needed for Phase 1"), edit the plan and
re-confirm. Iterate until aligned.

### Step 3 — Implement one major task at a time

For each major task in order:

1. **Mark it 🟡 in DEVELOPMENT_PLAN.md.** Save and stage.
2. **Use TaskCreate to track sub-tasks** inside the session — gives
   the dev real-time visibility into progress.
3. **Work through sub-tasks**. For each sub-task, in this order:
   **If this sub-task touches `frontend/`, read `frontend/CLAUDE.md` now** before
   writing any code — component, state, and testing conventions live there.
   a. Write the implementation code.
   b. **Run static analysis** on every file modified in this sub-task.
      See `docs/protocols/STATIC-ANALYSIS.md` for the full loop (ruff → mypy → bandit
      for Python; tsc → eslint for TypeScript). Do not advance to (c) until
      the loop exits clean or unresolved findings have been surfaced to the dev.
      This step is non-skippable — equivalent in weight to the tests that follow.
   c. Write tests for the sub-task.
   Mark the sub-task complete only after (a)–(c) all pass.
4. **Update affected AGENT.md sections** in the same commit per the
   normal BRD rule. The plan tracks WHAT/HOW; AGENT.md tracks WHY/SPEC.
5. **Add HippoDb logging to every module introduced or modified in this task.**
   For every function that calls `HippoClient` (ingest, think, query, link,
   fabric init, seed load): get a `hippodb.*` logger and wrap the call with
   `log_req(…)` before and `log_res(…)` after. Use `log.exception("…")` in
   every `except` block. See root `CLAUDE.md` → "Logging — HippoDb operations" for
   the full convention. A module that touches HippoDb with no logging is
   considered incomplete — do not move to step 6 until this is done.
6. **Run `make test` green** before considering the task done.
7. **Mark it 🟢 in DEVELOPMENT_PLAN.md** + fill the commit hash field.
8. **Commit** with everything — plan, doc, code, tests — in one commit.
   Message format:
   ```
   <area>: <one-line summary of major task>

   <2–4 paragraph body explaining the WHY (cite AGENT.md §s), the
   approach, and any decisions worth an entry in `docs/decisions/DECISIONS.md` (§13)>

   Major task N done per DEVELOPMENT_PLAN.md.
   ```
9. **Move to the next major task.**

Never skip ahead. Never bundle two majors in one commit. If you
discover mid-implementation that the plan was wrong, **stop and
update the plan first** — then continue or restart from a clean point.

### Step 4 — At end of phase

When all major tasks are 🟢:

1. Archive the phase plan: `mv DEVELOPMENT_PLAN.md docs/plans/phase-N.md`.
2. Bump `phase: N+1` in AGENT.md front-matter.
3. Add a row to `docs/decisions/DECISIONS.md` (§13) recording the phase completion.
4. Wait for the dev to scope Phase N+1 before starting a new plan.

### Status reporting — terminal-friendly graphics

**Read `docs/protocols/REPORTING.md` at the start of Step 1 (plan creation) and
keep it in context for the full implementation phase.** It defines three
mandatory formats (compact task-done, full status, in-progress sub-task
view), rendering rules (progress bar chars, box drawing, tree markers),
and when not to render. Do not emit progress graphics without having read
that file first.

### Reporting delivery status to Luthen HQ

After marking a major task 🟢 in `DEVELOPMENT_PLAN.md` and committing it, run:

    make hq-sync

This reports the plan's phase/major-task/sub-task status to Luthen HQ, where it
appears on the company-wide `/projects` page. It is a reporting side-effect, not
a gate: it never fails a commit, and a repo without `LUTHEN_HQ_KEY` set skips
silently. Safe to run repeatedly — each sync is a full snapshot, so running it
twice changes nothing. `backend/.env.example` documents the two variables it
needs; see `backend/scripts/hq_report.py`'s own module docstring for the wire
contract (`luthen-hq/docs/DT-CONTRACT.md`) and `--dry-run`/`--strict` flags.

### When NOT to use a plan

- **Single-file bug fixes** — just fix it, write a test, commit.
- **Test-only changes** — no plan needed.
- **Doc-only changes that don't touch code** — no plan needed.
- **Refactors of existing working code** — these get their own micro-plan
  inline in the commit message, not a top-level plan file.

The plan exists for *new feature work that spans multiple files
and commits*. That's where lack of upfront structure has cost the
most historically.
