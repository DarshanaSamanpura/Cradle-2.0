# Upgrading a project to a newer Cradle version

**Only jumping a patch version** (`v1.1.1` -> `v1.1.2`, same
`MAJOR.MINOR`)? Use
[`UPGRADING-CRADLE-PATCH.md`](UPGRADING-CRADLE-PATCH.md) instead — a
single self-contained script does it mechanically, no reconciliation
session needed. This guide is for a minor or major jump.

## Taking Cradle's commits with git — preferred when Cradle's repository is reachable

A project starts from a Cradle release as a fresh repository, so it shares no
history with Cradle — but git can still bring Cradle's commits across. When the
project can reach a Cradle checkout (a local path, or the Bitbucket remote), take
Cradle's changes **commit by commit with `git cherry-pick`** rather than copying
files. Cherry-pick merges three ways: a file the project has changed (`role.py`,
`App.tsx`, the theme) shows a conflict instead of being silently overwritten, which
copying a file would do; and `-x` records which Cradle commit the project holds.
(`CRADLE-DECISIONS.md` #77.)

**Once, in the project:**

```bash
git remote add cradle <path-or-URL-of-Cradle>   # fetching only reads it; nothing is pushed
```

**For each upgrade:**

1. Branch: `git switch -c upgrade/cradle-<version> main`.
2. `git fetch cradle <branch>` — the Cradle branch or tag holding the commits.
3. Find what is missing. Every earlier take left "(cherry picked from commit
   <hash>)" in the project's log (`git log --grep "cherry picked from"`); take
   Cradle's commits after the last one, oldest first, from `CHANGELOG.md`'s list.
4. `git cherry-pick -x <hash>` for each, in Cradle's order. Subject kept as
   Cradle wrote it, or `cradle: take <decision or finding> (<hash>)`.
5. Resolve conflicts by these rules:
   - **The project's side** in `AGENT.md`, `docs/decisions/DECISIONS.md`, and the
     project's own files and code.
   - **Cradle's side** in Cradle-owned files — `agent/authz/`, `agent/seats/`,
     `agent/services/` Cradle's packages, `agent/migrations/` (never `project/`),
     `docs/reference/`, `CRADLE-DECISIONS.md`, `CHANGELOG.md`,
     the README version line.
   - **Regenerate, never merge,** `backend/agent/authz/registry.json`:
     `make register-functions`, then `git add` it.
   - A conflict in a Cradle-owned file the project never meant to change is
     **drift** — stop and find out why before resolving it.
   - After a release-cut commit, set `cradle_version` in `AGENT.md`'s front-matter
     in the same take.
6. Run the fast gates and the tests the changes touch; at a release, the full
   gate (`make check`). Merge the branch into `main` only when green.

A project that cannot reach Cradle's repository reconciles from the version
history instead — the steps below.

## Without git — reconciling from the version history

A Cradle-based project is made into a fresh git history of its own, so it has
no `git pull` path back to this repo. The supported path instead:
bring the version-history files into the project and ask Claude Code,
working there, to reconcile them against the real codebase. It's
deliberate reconciliation, not a mechanical patch apply — a project may
have diverged (different auth, a custom frontend structure,
project-specific tools), so every proposed change needs review. (A patch
bump is exempt from that concern by definition — see the patch guide
above for why.)

## Step 1 — copy the version-history files in

Copy these from a current checkout of Cradle into the project you want to
upgrade:

- `CHANGELOG.md` (root) — every version, newest first: what changed, why, and
  (from v2.0.0) the upgrade steps in order. A project still on v1.x that needs
  more than its short entries finds the long notes in git at Cradle's tag
  `v2.3.1` (`docs/released_versions/`)
- `docs/decisions/CRADLE-DECISIONS.md` — Cradle's own decisions, which the
  changelog and the code cite as `CRADLE-DECISIONS.md #N`. Replace the project's
  copy wholesale; never merge it into `DECISIONS.md`, which is the project's own
  log and is never touched by an upgrade.

## Step 2 — figure out which version the project started from

Projects instantiated after this system was introduced carry
`cradle_version:` in `AGENT.md`'s front-matter — check that first.

Older projects have nothing stamped, so it's a judgment call based on
what's present:

- No `frontend/CLAUDE.md` or `.claude/commands/frontend-*` → predates `v1.6.0`.
- GCP-auth SDK install scaffolding still present (rather than
  `hippodb-agent-sdk` as a plain PyPI dependency) → predates `v1.7.0`.
- Chat transport is still a WebSocket (`/ws/chat`) with a JWT query param,
  not `POST /api/chat/stream` (SSE) with an `Authorization` header →
  predates `v1.8.0`.
- Chat still on `POST /api/chat/stream` and `frontend/src/lib/sse.ts`, not
  `POST /api/agui/...` and `frontend/src/lib/agui.ts` → predates `v2.4.0`.

## Step 3 — ask Claude Code to reconcile

A prompt that works well, once the files from Step 1 are in place:

> **I'm upgrading this project from Cradle `<version>` (or: I'm not sure
> which version — help me figure it out first). Read `CHANGELOG.md`
> starting just after that version, including each version's "Upgrading
> from" steps. For each change since our version, tell me whether it applies to
> this project as it exists today, and propose a diff for the ones that
> do — don't apply anything yet.**

Claude Code will read the relevant entries and reason about fit against
the actual code — a bug fix or doc restructure usually applies cleanly; a
new layer (a design system, a transport change) may not fit a project
that's since diverged, and that's a real judgment call, not a checklist.

## Step 4 — review before accepting

Treat each proposed change the way you'd treat any other Claude Code diff:
review it, push back on anything that doesn't fit what the project has
become, and apply the ones that do — one at a time is safer than a single
giant catch-up commit, especially across several version jumps.

There's no dedicated skill for this; a generic Claude Code session reading
these docs against the real codebase has enough context to do it.

---

## New capabilities after an upgrade

An upgrade often adds capabilities (`make register-functions` lists them in the
`registry.json` diff). An administrator appointed with `CAPABILITIES="*"` — or
`resource:*` covering them — holds them at once (`CRADLE-DECISIONS.md` #68). One
appointed before that decision holds a snapshot: run their `make authz-grant` once
more with the same `CAPABILITIES`, which now records the pattern. Groups built from
exact keys — every group a project defines in AGENT.md §10 — get new capabilities
only when someone grants them: decide which roles should hold each one.

## Document search (v2.3.0)

The documents a seat knows leave HippoDb for an index in the app database
(`CRADLE-DECISIONS.md` #107). Before the upgrade starts:

- **Production PostgreSQL needs pgvector.** Migration 0035 runs
  `CREATE EXTENSION IF NOT EXISTS vector`. Managed services (RDS, Cloud SQL, Azure,
  Supabase, Neon) offer it; on your own server install the package for your PostgreSQL
  version. If the app's database user may not create extensions, an administrator runs
  `CREATE EXTENSION vector;` once in the app's database, and the migration then passes.
- **The dev database volume.** `docker-compose.dev.yml` now runs `pgvector/pgvector:pg17`
  (Debian) instead of `postgres:17-alpine`, initialized with `--locale=C.UTF-8` so text
  sorts as before. A volume created by the old image still opens, but its indexes were
  built under another collation library: either recreate it — `docker compose -f
  docker-compose.dev.yml down -v`, which **deletes the dev data** — or keep it and run
  `REINDEX DATABASE cradle_agent;` once. Tests start their own container and need nothing.
- **Set `EMBEDDING_MODEL`** in `backend/.env` (`openai/text-embedding-3-small` unless
  AGENT.md §7 → Models says otherwise), with that provider's key. Without it, seats read
  the contents of their documents and open sections by name.

Then: migration 0036 drops `seat_documents`; the `HELP` concepts #103 wrote into fabrics
stay there, unused. `agent/knowledge.py` and `KNOWLEDGE_ROOT` are unchanged. A replaced
chat or seat handler adds the tools with `agent.runtime.document_tools.for_seat(seat_id,
embedder)`; a replaced Screen Assistant prompt should say to search the manual first
(`agent/runtime/prompts.py`). Add the Embeddings row to AGENT.md §7 → Models.

## Adopting client requests (v1.9.0)

A project locked before v1.9.0 has no Client Request support yet. Copy
these in from a current Cradle checkout, then reconcile the same way as
any other upgrade (review each file against what the project has already
diverged into — don't blind-overwrite):

- `docs/protocols/CLIENT-REQUEST-INTAKE.md` (the full procedure), and `CLAUDE.md`'s
  authority rule, "Client requests" pointer and Step 0 locked-project guard —
  merge those into the project's own existing `CLAUDE.md` content, don't replace
  the file.
- The `AGENT.md` register stub — an empty, unnumbered `## Client requests`
  H2, appended **last**, exactly as
  [`docs/templates/agent-md-template.md`](../templates/agent-md-template.md)
  has it. Appending it does not affect `make audit-agent-md`'s structural
  check, since that check only looks at numbered `## N.` sections.
- `docs/templates/client-request-template.md` — the blank CR template.
- `docs/client-requests/README.md` — the one-paragraph folder orientation.
- `docs/reference/CLIENT-REQUESTS.md` — the register grammar, tag rules,
  and worked example the procedure depends on.
- The `cr-pull` `Makefile` target (wraps `hq_report.py --pull-crs`).
- `backend/scripts/hq_report.py` at `1.7.x` or newer — the register parser
  and `--pull-crs` mode are new in v1.9.0; an older copy won't have them.
  Confirm with `grep -n "^CLIENT_VERSION" backend/scripts/hq_report.py`.

Nothing here is retroactive — a project's `docs/client-requests/` folder
stays empty until the first CR actually arrives from Luthen HQ.

---

## Adopting the authorization framework (v2.0.0)

A per-user project before v2.0.0 has authentication (JWT) but no
authorization: any logged-in user can call anything. Adopting the framework is
a real change to how the backend is organised, so reconcile it deliberately —
Claude Code should read `docs/reference/AUTHORIZATION.md` first, then propose a
plan rather than copying files in wholesale.

**Prerequisites, before anything else:**

- **PostgreSQL 15+** as the app database (the framework's schema uses
  `UNIQUE NULLS NOT DISTINCT`). A project still on SQLite takes the PostgreSQL
  half of this release first — see `CHANGELOG.md` → [2.0.0], "Upgrading,
  step 1".
- The app's database user may **create tables, functions and triggers** —
  the schema, including the cache-invalidation triggers, is applied at startup.
- One **extra connection per backend process** (the permission cache's
  `LISTEN`); behind PgBouncer in transaction-pooling mode, point `APP_DB_URL` at
  PostgreSQL directly or set `AUTHZ_CACHE_SIZE=0`.

**Copy in from a current Cradle checkout** (reconcile, don't overwrite):

- `backend/agent/authz/`, `backend/agent/events/`, `backend/agent/transactions.py`,
  `backend/agent/services/` (including `authz_admin/`), and the routes
  `identity.py`, `errors.py`, `authz_routes.py`, `authz_admin_routes.py`.
- `backend/agent/server.py`'s lifespan: schema, registry sync, permission cache
  and listener, event bus and audit sink, `@transactional`'s pool, the
  correlation middleware and the exception handlers — merge into the project's
  own `server.py`.
- `backend/scripts/register_functions.py`, `authz_grant.py`, `audit_authz.py`,
  and the Task 9 call in `audit_hardening.py`; the `register-functions` and
  `authz-grant` `Makefile` targets.
- `[tool.cradle.authz]` and `single_fabric_routers` in `backend/pyproject.toml`;
  `redis` in its dependencies; the event-bus and cache settings in
  `backend/.env.example`; Redis in `docker-compose.dev.yml`.
- `CLAUDE.md`'s "Authorization" locked decision and
  `docs/protocols/DEVELOPMENT-PLAN.md` → "From BRD to authorization"; `backend/CLAUDE.md`'s "Authorization" section;
  `docs/protocols/HARDENING-TASKS.md` Task 9.

**Then, in the project itself — this is the real work:**

1. Move each route's logic that reaches data into a service function under
   `agent/services/<domain>/`, decorated with `@requires` and a risk class,
   and make the route call it with `Depends(get_principal)`. `make audit`
   Task 9 lists every place still reaching the database directly.
2. Run `make register-functions` and commit `registry.json`.
3. Map the project's roles and visibility rules onto groups and restrictions —
   `docs/protocols/DEVELOPMENT-PLAN.md` → "From BRD to authorization". Where the BRD does not say, it is
   a 🔴 for the client, not a default.
4. Appoint the first administrator: `make authz-grant EMAIL=...`, then create
   the role groups through `/api/admin/*`.
5. Users sign in again once — tokens issued before the upgrade get 401 from the
   new endpoints until their principal row exists, which login creates.

---

See [`RELEASING-CRADLE.md`](RELEASING-CRADLE.md) for how Cradle maintainers cut a
new release.
