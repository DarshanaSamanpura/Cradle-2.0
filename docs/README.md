# docs/

Extra documentation for Cradle agents. `CLAUDE.md` (platform rules)
and `AGENT.md` (this agent's BRD) live at the project root; longer-form
material lives here, split into three kinds.

## `guides/` — how to do something

- **[SEED-AUTHORING.md](./guides/SEED-AUTHORING.md)** — the six-phase
  workflow for building the agent's initial brain (ontology → foundation
  → relationships → rules → workflows → tests), with a worked example.
  Read this as soon as you've locked the BRD.
- **[DEVELOPER-SETUP.md](./guides/DEVELOPER-SETUP.md)** — installing GNU Make
  on Windows and Linux, and running `make install` to set up the
  backend venv (with SDK) and frontend dependencies.
- **[DEV-ENVIRONMENT.md](./guides/DEV-ENVIRONMENT.md)** — running the agent
  locally: native `make dev` for fast iteration, and
  `make docker-dev-up` for a Linux-parity environment that catches
  OS-specific failures before deployment.
- **[PROMPT-COOKBOOK.md](./guides/PROMPT-COOKBOOK.md)** — Claude Code prompts
  that drive common dev tasks (adding tools, promoting fabric strategy,
  auditing drift, wiring the real SDK, etc.).
- **[VOICE-FEATURES.md](./guides/VOICE-FEATURES.md)** — which xAI/Grok voice
  API to reach for (Voice Agent, TTS, STT, Ephemeral Tokens) and the
  non-obvious behavior in each. Read this if an agent's capabilities
  (AGENT.md §5) include a spoken interface.
- **[UPGRADING-CRADLE.md](./guides/UPGRADING-CRADLE.md)** — catching a
  project up to a newer Cradle version using `CHANGELOG.md` and Claude
  Code, since a Cradle-based project
  has no `git pull` path back to this repo.
- **[BACKEND-RECIPES.md](./guides/BACKEND-RECIPES.md)** — building what projects add
  again and again: forms, documents, buddies, agents on events, invited emails, the
  setup assistant, org templates, every `@requires` option. `backend/CLAUDE.md` says
  when each applies.
- **[RELEASING-CRADLE.md](./guides/RELEASING-CRADLE.md)** — for Cradle's
  maintainers: how a release is cut, and what its `CHANGELOG.md` entry must say.

## `reference/` — what something is

- **[HIPPODB.md](./reference/HIPPODB.md)** — primer on fabric / seed / concepts /
  intents / bridges. Read this first if you're new to Hipo Agents.
- **[FABRIC-NAMING.md](./reference/FABRIC-NAMING.md)** — how fabric names are
  chosen and why, so deployments don't silently share memory.
- **[STATIC-ANALYSIS-OVERVIEW.md](./reference/STATIC-ANALYSIS-OVERVIEW.md)** —
  what the static analysis system is and why it exists. For the operational
  protocol Claude Code follows, see `protocols/STATIC-ANALYSIS.md`.
- **[AUTHORIZATION.md](./reference/AUTHORIZATION.md)** — the authorization
  framework: the service layer as the single enforcement point, principals and
  the Buddy system, the function registry, risk classes, the event bus. Built for
  people and for agents (agent seats, delegation, the tool adapter).
- **[AGENT-RUNTIME.md](./reference/AGENT-RUNTIME.md)** — the reference agent
  runtime: chat with an agent seat, seats working on events, the setup assistant
  and the approval classifier, and how to replace any of them.
- **[VIRTUAL-EMPLOYEES.md](./reference/VIRTUAL-EMPLOYEES.md)** — agents as seats
  on the organization chart: positions held by humans or agents, delegation,
  routing between seats, the exception inbox, performance. **Being built in
  phases** — each section says what is built.
- **[INBOX.md](./reference/INBOX.md)** — the inbox, the risk gate and budgets:
  items and versioned proposals, approval by button or message and its guards,
  deadlines, vacancies, facts. Decided and built 2026-10-04.
- **[EVENT-DRIVEN-WORK.md](./reference/EVENT-DRIVEN-WORK.md)** — how work moves
  between seats: who may hear an event, declared subscriptions and filters, the
  case journal, the seat runtime, claims, piles and sweeps. Decided 2026-10-04;
  being built.

## `protocols/` — the canonical backing for a CLAUDE.md section

Each of these is the deeper reference a CLAUDE.md instruction points to —
read them when CLAUDE.md tells you to, not preemptively. Root `CLAUDE.md` →
"Procedures" says which one applies when.

- **[AGENT-MD-RECONCILE.md](./protocols/AGENT-MD-RECONCILE.md)** — bringing an
  externally-authored `AGENT.md` into line when `make audit-agent-md` reports gaps.
- **[BRD-INTERVIEW.md](./protocols/BRD-INTERVIEW.md)** — the first-session
  interview (org chart and agents, buddies, frontend design) and locking the BRD.
- **[CLIENT-REQUEST-INTAKE.md](./protocols/CLIENT-REQUEST-INTAKE.md)** — taking in a
  Client Request: gates, numbering, commits, fast path.
- **[DEVELOPMENT-PLAN.md](./protocols/DEVELOPMENT-PLAN.md)** — the development
  phase: writing the plan, BRD → authorization, hardening, the per-task loop.

- **[HARDENING-TASKS.md](./protocols/HARDENING-TASKS.md)** — mandatory
  post-implementation checks applied at the end of every Phase 1.
  Each task is conditional on the technologies used (SSE chat streaming,
  PostgreSQL, Windows dev environment).
- **[LLM-ROUTING.md](./protocols/LLM-ROUTING.md)** — multi-model routing setup,
  the mandatory if/else wiring pattern, and `.env` configuration.
- **[LOGGING.md](./protocols/LOGGING.md)** — the `hippodb.*` logger convention
  every `HippoClient` call site must follow.
- **[REPORTING.md](./protocols/REPORTING.md)** — terminal-friendly progress
  graphics for development plans (compact task-done, full status, in-progress
  sub-task view).
- **[SDK-LINKAGE.md](./protocols/SDK-LINKAGE.md)** — wiring
  `hippodb-agent-sdk` (when and how), known SDK issues and the timeout-wrapping
  pattern that mitigates them.
- **[STATIC-ANALYSIS.md](./protocols/STATIC-ANALYSIS.md)** — the mandatory
  per-sub-task static analysis loop (ruff → mypy → bandit / tsc → eslint).

## Where the rest of the docs live

- `CLAUDE.md` (root) — what makes a HippoDb agent; locked decisions;
  BRD workflow; anti-patterns. **The AI reads this on every session.**
- `AGENT.md`  (root) — the BRD for *this* specific agent. Source of
  truth for code; updated in lockstep with every behavior change.
- `STARTER.md` (root) — human tour of the repo layout and customization
  map.
- `README.md`  (root) — 5-minute quickstart.
- `CHANGELOG.md` (root) — the whole version history, newest first, each
  version's upgrade steps included. See
  [`guides/UPGRADING-CRADLE.md`](./guides/UPGRADING-CRADLE.md) if you're
  upgrading a project that started from an older Cradle release.
- `docs/prompts/` — design-system presets and the BRD's frontend-design
  interview guide (`custom.md`).
- `docs/templates/` — reference templates: `development-plan-template.md`
  (copied to the repo root when a development plan starts) and
  `agent-md-template.md` (the canonical structural reference `make
  audit-agent-md` checks `AGENT.md` against — see CLAUDE.md's Step 0).

## Add your own

Project-specific docs (architecture decisions that don't fit AGENT.md
§13, integration runbooks, post-mortems) belong here. Keep CLAUDE.md
and AGENT.md tight by parking longer reading material in `docs/` and
linking from the BRD.
