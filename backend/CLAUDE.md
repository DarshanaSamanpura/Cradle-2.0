# Cradle Backend — Claude Code Conventions
# Read this alongside the root cradle/CLAUDE.md (BRD workflow, platform-wide rules, static analysis gate).
# This file exists because backend/ had no file-size or layering discipline: server.py and
# tools.py were growing into single-file dumping grounds for every new route and tool. This
# doc fixes that going forward — it does not mandate a big-bang rewrite of what already exists.

## Stack

- Python 3.12, FastAPI, Pydantic v2, uvicorn
- PostgreSQL (app-user db, via `agent/db.py` on psycopg 3 + a connection pool) + HippoDb
  (the agent's brain, via `agent/fabric.py`). Only per-user mode opens a database
  connection; single-fabric mode needs no PostgreSQL at all.
- JWT (`PyJWT`) + `bcrypt` for per-user auth
- pytest + pytest-cov (80% floor on `agent/`, locked in root CLAUDE.md). The app-database
  tests run against a throwaway PostgreSQL container via testcontainers, so **a running
  Docker daemon is a prerequisite for the suite** — it fails, loudly and by name, without
  one rather than skipping those tests.
- ruff, mypy, bandit — see `docs/protocols/STATIC-ANALYSIS.md`

## Guiding principles (the "rule book")

There's no Python-native "Clean Code" — the closest industry equivalents, in order of
how directly they apply here:

1. **Robert C. Martin, *Clean Code* (2008)** — language-agnostic. The parts that matter
   most for this codebase: functions do one thing, at one level of abstraction; a function's
   argument count should be small; error handling is its own concern, not interleaved with
   logic; a module's public surface should read like a table of contents for what it does.
2. **Mariano Anaya, *Clean Code in Python* (Packt)** — the same principles translated into
   idiomatic Python: EAFP over LBYL, context managers over manual cleanup, dataclasses/Pydantic
   models over long parameter lists, avoiding boolean "flag" arguments that make a function do
   two things.
3. **PEP 8** (style), **PEP 257** (docstrings), **PEP 20 / the Zen of Python** — "flat is
   better than nested," "simple is better than complex," "readability counts." `ruff` already
   enforces most of PEP 8 mechanically.

Root `CLAUDE.md` already sets the comment policy (write none unless the WHY is non-obvious)
and the anti-premature-abstraction rule (don't design for hypothetical requirements). Both
apply here without modification. What this doc adds is the *structural* discipline those
principles imply but don't give numbers for: when a file or function has grown enough that
it's no longer "one thing."

### Size thresholds

Not hard build failures (except complexity, see below) — treat them as a self-check at the
static-analysis step of every sub-task, same weight as the ruff/mypy/bandit loop.

| Unit                        | Reconsider at | Split before commit at |
|------------------------------|:---:|:---:|
| Function / method             | 25 lines | 40 lines |
| Route handler body (in `routes/`) | 15 lines | 30 lines — logic belongs in a helper, not the handler |
| Module / file                 | 200 lines | 350 lines |
| Class                          | 150 lines | 250 lines |
| Positional/keyword args         | 3 | 4 — bundle into a Pydantic model or dataclass past this |
| Nesting depth                   | 2 | 3 — use guard clauses / early returns instead |

`register`/`login` in `agent/routes/auth_routes.py` sit near the top of this range (~25 lines
each: persist → seed the fabric with rollback-on-failure → mint a token) and are the calibration
reference for "still one cohesive step, not yet worth a service" — see "When to split a file."
A handler doing unrelated things back-to-back should split well before hitting this ceiling;
one that's this length because auth orchestration genuinely has this many sequential steps,
with no second caller yet, is the accepted shape, not a violation to "fix" on sight.

**Cyclomatic complexity is automated**: `ruff`'s mccabe check (`C90`, `max-complexity = 10`)
is wired into `backend/pyproject.toml` and runs as part of the existing mandatory ruff pass —
this is the one threshold above that's an actual gate, not just a self-check.

## Before writing any backend code

Check whether the capability you're building is actually locked:
- New route/capability → `AGENT.md §5 Capabilities` must not be 🔴.
- New external system → `AGENT.md §11 Integrations` must not be 🔴.
- New compliance-sensitive behavior → check `§10` for a conflicting hard rule first.

This is the same gate root `CLAUDE.md` already describes ("Update-first, code-second") —
restated here because it's the most common way backend work jumps ahead of the BRD.

## Feature development order

For any new capability, follow this sequence — don't scaffold layers you don't need yet
(see "When to split a file" below):

1. **Schema** — Pydantic request/response models. Start in the route file itself; only
   extract to `schemas/<domain>.py` once more than one route file needs the same shape.
2. **Route** — a thin FastAPI adapter: parse request → call one function → shape response.
   Add it in `agent/routes/<domain>.py` (see Folder Structure).
3. **Tool** (only if the LLM should be able to invoke this) — implementation in
   `agent/toolkits/<domain>.py`, registered with `agent/tools.py`'s `register_tool`.
4. **Extract to a service** — once the route mixes unrelated concerns, or a second caller
   (a route AND a tool) needs the same logic, pull it into `agent/services/<domain>/`.
   A service function takes plain values in, returns plain values out — no `Request`, no
   `HTTPException`. The route/tool translates a service's domain exception into the right HTTP
   status or tool-error shape. Crossing the size threshold is a prompt to look, not an automatic
   trigger — a handler that's long because it's one cohesive sequence of steps with a single
   caller (see `register`/`login` in "Size thresholds") can stay put.
5. **Tests** — mirror the module path (see Testing below).
6. **Static analysis** (`docs/protocols/STATIC-ANALYSIS.md`), then **AGENT.md update**, same commit —
   both already mandatory per root `CLAUDE.md`.

This mirrors the frontend's `types → api → hooks → UI → router → tests` pipeline
(`frontend/CLAUDE.md`), adapted to a request/response backend instead of a client.

## Folder structure

```
backend/
  agent/
    server.py             ← app factory ONLY: create_app(), logging/config wiring,
                             Cradle's own include_router(...) calls. Cradle's file — a
                             project never edits it: its routes are found by folder.
    discovery.py          ← finds the project's route modules and toolkits by folder
                             (CRADLE-DECISIONS.md #67)
    routes/                ← one file per AGENT.md §5/§11 capability domain. Every module
                             here with a module-level `router` is included at startup;
                             names starting `_` are private helpers
      dependencies.py       ← get_settings/get_handler/get_seed_fn — FastAPI Depends providers
                               reading app.state; every route handler takes these instead
                               of closing over shared values (see "Recipes" below)
      health.py             ← GET /api/health
      auth_routes.py          ← /api/register, /api/login, /api/me
      agui_routes.py           ← /api/agui/* — chat over AG-UI (CRADLE-DECISIONS.md #112)
      buddy_routes.py          ← /api/org/buddies*, /api/me/buddy* — buddies (#114)
      chat_targets.py          ← who a chat is with, resolved before the stream
      identity.py              ← get_principal: the request's resolved Principal
      errors.py                ← domain exceptions → 403 / 404
      authz_routes.py          ← /api/me/entitlements, /api/admin/* (per-user mode)
      org_chart_routes.py      ← /api/org/* — the organization chart (per-user mode)
      seat_routes.py           ← /api/me/seats, /api/me/seat — choosing the seat you act in
      agent_seat_routes.py     ← /api/org/agents/* — agent seats and delegation
      process_routes.py        ← /api/process/* — the process map, case view, bottlenecks
      <domain>_routes.py       ← new capability → new file, never appended to an existing one
    authz/                  ← authorization: Principal, @requires, the capability registry
      principal.py            ← who is asking (human or agent); frozen, built at the adapter
      capabilities.py         ← @requires and the declarations it collects
    events/                 ← the event bus @requires publishes to, the per-subscription
                               delivery gate, and the audit sink (in-memory by default,
                               Redis Streams when EVENT_BUS=redis)
    transactions.py         ← @transactional and connection() — the unit of work
    migrate.py              ← applies agent/migrations/NNNN_<slug>.sql at startup
    org_templates/          ← organization chart templates, one JSON per business domain
    migrations/             ← every change to an existing table; README has the rules
    seats/                  ← the seat runtime: events → wake-ups → claims → the agent
    jobs.py                 ← the job runner: deadline escalation, budget warnings, sweeps
    services/               ← business logic extracted out of a route/tool per rule 4 above
      <domain>/               ← a PACKAGE per domain, never one file — see below
        queries.py            ← reads
        commands.py           ← writes
        projections.py        ← column shaping for authorization level 3
    schemas/                 ← Pydantic models shared across >1 route file
      <domain>.py
    toolkits/                 ← tool implementations (the content half of tools.py)
      adapter.py               ← how an agent's tool call runs: builds its Principal through
                                  the permission cache, offers only tools its seat holds
      <domain>.py              ← CustomTool instances for one domain, registered at import
    seed/                       ← ALREADY follows this convention — the reference pattern
      concepts.py, bridges.py, intents.py, rules.py, workflows.py, anchors.py
    tools.py                     ← stays the thin mechanics file: CustomTool, register_tool,
                                    tool_names, TOOLS. Imports every `toolkits/<domain>.py`
                                    at the bottom (discovery.py) so each registers its tools.
                                    Cradle's file — a project never edits it.
    role.py, fabric.py, db.py, auth.py, settings.py,
    logging_config.py, memory_anchor.py, chat.py   ← unchanged; already single-responsibility
                                                       at a reasonable size, no action needed
  scripts/                       ← unchanged; already one file per operational concern
  tests/
    routes/test_<domain>.py
    services/<domain>/test_queries.py
    toolkits/test_<domain>.py
    ...                          ← mirrors agent/ 1:1, same rule as frontend's test placement
```

`agent/seed/` is the existing proof this pattern works here: five primitive types, five files,
none of them touching the others' concerns. `routes/`, `services/`, `toolkits/` are that same
idea applied to the two files that were actually growing unchecked.

**`server.py` and `tools.py` keep their paths** — many docs (`PROMPT-COOKBOOK.md`,
`VOICE-FEATURES.md`, `LLM-ROUTING.md`) reference them directly as the
canonical entry points. This convention changes what lives *inside* them, not where they are.

## When to split a file

Don't pre-create `routes/`, `services/`, `schemas/`, or `toolkits/` for a capability that
doesn't exist yet — same anti-preemption rule as `frontend/CLAUDE.md`'s folder structure
("start close to the consumer; extract upward, not preemptively") and root `CLAUDE.md`'s
abstraction rule. Concretely:

- **First route/tool for a new domain**: write it directly in a new `routes/<domain>.py` (or
  `toolkits/<domain>.py`). One file is not premature structure — it's just where new code goes.
- **A domain is a package, not a file.** `services/<domain>/` split by responsibility —
  a single `<domain>_service.py` becomes exactly the dumping ground this layering exists
  to prevent. Start with the split a domain actually needs and extract further as the size
  thresholds bite, not preemptively.
- **Extract to `services/`**: only when the size threshold is crossed, or the same logic is
  needed by more than one route/tool.
- **Extract to `schemas/`**: only when more than one route file needs the same Pydantic model.
- Existing small, stable, single-responsibility modules (`fabric.py`, `db.py`, `auth.py`, …)
  do **not** need to be retrofitted into this structure. Apply it to new/growing surfaces —
  today that means `server.py`'s route bodies and `tools.py`'s tool bodies.

## Tool decomposition (`tools.py` → `toolkits/`)

`agent/tools.py` stays exactly what it is today: `CustomTool`, `register_tool`, `tool_names`,
and the `TOOLS` list. It's already the correct "mechanics, not content" shape. What changes is
where tool *implementations* live once there's more than a placeholder:

```python
# agent/toolkits/summary.py
from agent.tools import CustomTool, register_tool


def _get_week_summary(user_id: str | None = None) -> dict:
    ...  # calls into agent/services/summary/ once that exists


register_tool(
    CustomTool(name="get_week_summary", description="...", handler=_get_week_summary)
)
```

`agent/tools.py` imports every `toolkits/<domain>` module once, at its bottom (`agent/discovery.py`),
so the `register_tool` calls fire on import — add the file and it is loaded; never add imports
to `tools.py`. One domain per file — never append a second domain's
tools to an existing `toolkits/<domain>.py`.

**When the model should not see the capability's own parameters** — the agent's own seat, a
dataclass — keep `handler` pointing at the `@requires` function (audit Task 9f) and give the tool
`parameters` (the JSON schema the model sees) and `arguments` (`(principal, model_args) ->
handler kwargs`, raising `ValueError` for anything it will not take). The adapter applies it
before the gate. `agent/toolkits/schedules.py` is the worked example: the seat comes from the
principal, never from the model. `always_on=True` sends a tool every turn instead of waiting for
discovery — use it only for what must work on the first ask; each one costs tokens every turn.

## Error handling

- Services raise domain-specific exceptions (plain Python `Exception` subclasses) — never
  `HTTPException`. `HTTPException` is a `routes/` concern only.
  Tool handlers catch the same domain exceptions and return a tool-error shape — never let a
  raw exception cross the SDK tool boundary uncaught.
- Every `HippoClient` call site — in a service, a route, or a toolkit — follows
  `docs/protocols/LOGGING.md`: `log_req`/`log_res` around the call, `log.exception` in the `except`.

## Recipes — read the section before building one of these

Each lives in `docs/guides/BACKEND-RECIPES.md`. The rule on the right holds whether or not
you have read it.

| Building | Section | The rule never to miss |
|---|---|---|
| A route module with more than one route | "Handlers are top-level functions, not closures" | Handlers are top-level functions on a module-level `router`, taking shared values through `Depends(...)` — never closures in a factory (mccabe sums them) |
| A first capability end to end | "Worked example — adding a capability" | Startup finds routes and toolkits by folder — never edit `server.py` or `tools.py`; keep unfinished modules out of those folders |
| A capability with limits, facts, related records, audit fields or no-teach corrections | "Declaring a capability — every option" | Never declare the built-in `calls` metric; every option is a literal |
| An organization chart template | "Adding an organization chart template" | Never put capability keys in a template; bump `version` when changing one others imported |
| A form the Screen Assistant fills | "Fillable forms" | Its `tools` are read capabilities, row- and column-restricted as for people; the save reports with `record_submit`, inside its own transaction |
| Documents a seat should know | "Documents a seat knows" | The document index is not memory: never write what an agent learns there, never load documents into HippoDb |
| A service that changes holdings or memberships, or schedules, subscribes or delegates to a seat | "Buddies" | Call `buddies.reconcile(cur, tenant)` / `buddies.refuse(cur, seat, ...)`; never build a buddy's principal by hand |
| Anything that reacts to business events or sends notifications | "Running agents on events" | **Reactions are agents' work** — never a plain-code subscriber, outbox worker or project job. Read the record by id, never trust the event body; outside effects refuse an exact repeat for the same case |
| Joining people to a tenant (`**Tenancy:** multi`) | "Verifying invited emails" | Install `tenancy.install_email_verifier`; never return `True` without proof (`make audit` Task 11) |
| The setup assistant, or a replacement for it | "Setting up agent seats by conversation" | An assistant proposes only from its context and never calls a capability itself |

## The organization's day

Ask `agent/business_time.py` for "today" and "now" — never `date.today()`,
`datetime.now()` or SQL `current_date`, which give the server's or UTC's day.
It reads `BUSINESS_TIMEZONE`, the zone agent budgets, schedules and what agents are
told the time is already use; cut a day in SQL with
`(<ts> AT TIME ZONE <business_time.zone_name()>)::date`. One zone for the
deployment (`CRADLE-DECISIONS.md` #71, #72).

## Lists are paged

Every capability that returns a list of records takes a `PageRequest` and returns a
`Page` — `{"items": [...], "next_cursor": str | None}` — through `agent/paging.py`
(`CRADLE-DECISIONS.md` #78); its route takes `page: PageRequest = Depends(page_params)`
(`agent/routes/_paging.py`) for `?limit=` (default 50, at most 200) and `?cursor=`.
Paging is keyset: name the sort columns once, as `(sql_expression, postgres_type)`
pairs, ascending, never NULL (`COALESCE`), ending with the id; then

```python
_BY_NAME = (("w.name", "text"), ("w.id", "uuid"))

rest, rest_params = paging.tail(_BY_NAME, page)
cur.execute("SELECT w.id, w.name" + paging.sort_keys(_BY_NAME)
            + " FROM widgets w WHERE w.tenant_id = %s" + rest, (tenant, *rest_params))
return paging.page_of(cur.fetchall(), page, paging.row_key, _shape)
```

Newest first is an ascending key too: `("-extract(epoch FROM created_at)", "numeric")`.
Filter by row restrictions inside the query, before paging, so a page never reveals
how many rows are hidden. Add `total` only where a screen shows a count. A list built in
Python pages with `paging.page_list`. Never return a bare list from a list endpoint,
and never cap one silently with a `LIMIT`.

## Changing the database schema

A **new** table may go in its module's baseline `init_schema` DDL. A change to a table
that **already exists** — a column, a widened `CHECK`, an index — is a new numbered file in
`agent/migrations/project/` (a project's own sequence, from `0001`; `agent/migrations/`
itself is Cradle's), never an edit to the baseline `CREATE TABLE`: existing databases skip
that statement, so the edit would reach fresh databases only. Never edit or delete a
migration once applied; startup refuses either. Rules: `agent/migrations/README.md`.

## Static analysis

See root `CLAUDE.md → Static analysis` and `docs/protocols/STATIC-ANALYSIS.md` for the mandatory
per-sub-task gate. `ruff` now also runs mccabe (`C90`, `max-complexity = 10`) — a function
that fails this check is failing the same gate a lint error would, not a separate step.

## Authorization

Every tool except the memory tools is backed by a capability (`make audit` Task 9f): a
`CustomTool`'s `handler` is a `@requires` function — a service function, or the tool's own
function in `toolkits/` — and an SDK `BaseTool` in `toolkits/` calls one from `execute`.

Every public function in `services/` (and every tool in `toolkits/`) is a **capability**:
it takes `principal: Principal` as its first positional parameter and carries
`@requires("<resource>:<action>")`. Both are enforced at import time, so a function that
forgot either fails the build rather than shipping unprotected. Capabilities raise domain
exceptions, never `HTTPException` — the adapter translates.

The full model, and why enforcement lives in the service layer rather than at the route or
in the database, is `docs/reference/AUTHORIZATION.md`.

A route that needs the caller takes `principal: Principal = Depends(get_principal)`
(`agent/routes/identity.py`) and hands it to the service. Never build a `Principal` in a
route from token claims yourself: its tenant and permissions come from the database, through
the cache, and a `NotPermitted` from the service becomes a 403 without any handler code.

`@requires` also **emits an event on every call**, succeeded or failed (a denial included),
with the return value as its body. The bus re-checks every subscriber's current permissions
on every delivery, so a body never reaches someone who could not have queried it — which
only holds because **every subscription goes through `bus.subscribe(Subscription(...))`**.
Never hand a subscriber events any other way.

A service that writes to the database is `@transactional` (`agent/transactions.py`) and
reads its connection with `transactions.connection()`. The decorator commits on return,
rolls back on raise, and releases the events emitted inside only after the commit — so a
rollback never publishes a success that did not happen. Don't commit by hand inside one.

**Never call a model inside a unit of work once it has a connection.** A unit takes its
connection on the first `connection()` call, so call the model — or anything slow and
external — before your first query, or between two short transactions; never while
holding a lock. `post_message` and `converse` show both shapes (`CRADLE-DECISIONS.md` #47).

**A capability that calls a model or an outside service says so**: every `risk="external"`
capability does, and any other declares `@requires(..., outside=True)` — a capability that
reads a document with a vision model, say. The gate then runs it with no unit of work
around it and writes its journal entry after it returns; its limits and budgets are still
checked and counted first, in a short transaction of their own, and given back if it raises.
Such a function is **never `@transactional` itself** (`make audit` Task 9g): put its reads
and writes in short `@transactional` helpers called before and after the outside call
(`CRADLE-DECISIONS.md` #63).

### Registering a capability — do this every time you add one

Every function in `services/` and every tool in `toolkits/` must exist in the database
before any principal can be granted it. That registry is generated from the code, never
written by hand:

1. **Decorate it.** `@requires("<resource>:<action>", risk="read|write|irreversible|external")`.
   The key is the capability's *identity* — it is what a group grants and what the registry
   stores, and it outlives renames of the Python function. Omitting `risk` means
   *most restrictive*, so the capability is closed to agents until someone classifies it
   deliberately. If the capability acts on one record, add `entity="<param>"` naming the
   parameter holding its id, or `entity_from_result="<field>"` if it *creates* the record.
   Every other option — limits' `ledger`, `@fact`, `related`, `audit_fields`,
   `preauthorizable=False`, `learns=False` — is `docs/guides/BACKEND-RECIPES.md` →
   "Declaring a capability — every option".
2. **Run `make register-functions`.** It walks `services/` and `toolkits/`, reads the
   declarations out of the AST, and regenerates `backend/agent/authz/registry.json`
   together with the events each capability emits. The entry records `entity`,
   `entity_from_result` and `audit_fields` too, so all three must be literals, and
   its `description` is the docstring's first paragraph: write that paragraph for an
   administrator deciding whether to grant the capability.
3. **Commit the JSON in the same commit as the code.** A new entitlement is a reviewable
   change, not a side effect — the reviewer should see it in the diff.

The backend reconciles that file into `system_functions` and `system_events` at startup:
new capabilities are inserted, changed ones updated, and ones no longer in the code are
**retired rather than deleted**, so their grants survive as visible stale configuration
instead of being cascaded away by a deploy.

`make audit` fails when the registry and the code disagree, so forgetting step 2 breaks
the build rather than shipping an unregistered capability.

- **Never hand-edit `registry.json`.** It is generated; your edit is the next thing lost.
- **Never register a capability that does not exist in code.** The reconciler will retire it.
- A capability key must be a **string literal** — the registry is built by reading the
  source, not by importing it, so a key computed at runtime cannot be resolved.

## Testing

Mirrors the `agent/` tree 1:1: `tests/routes/`, `tests/authz/`, `tests/services/`,
`tests/toolkits/`. A
service function with no FastAPI dependency is the cheapest thing in this codebase to unit
test — that's the main reason to extract one once logic is reused or grows. 80% coverage on
`agent/` remains mandatory (root `CLAUDE.md`).

**Cradle's own tests declare only `example_` names.** Capabilities, piles, facts and case
records are global registries that refuse a name declared twice, and a project's tests load
its services beside Cradle's fixtures. So every name a test under `tests/` declares — a
fixture's or a test's own — starts `example_` (`example_invoice:read`), and a project's never
does; `tests/test_test_names_are_reserved.py` fails otherwise (`CRADLE-DECISIONS.md` #64).
A project's own tests of its own services use its real names.

## What NOT to Do

- Adding a new route as another closure inside `server.py`'s `create_app()`, or editing
  `server.py` at all → give it its own `routes/<domain>.py` with a module-level `router`;
  startup includes it.
- A new `routes/<domain>.py` written as `def create_router(settings, handler): ... @router.get
  def foo(): ...` with route bodies nested inside the factory → write handlers as top-level
  functions using `Depends(...)` from `agent/routes/dependencies.py`. Nested closures' branches
  sum into the enclosing function under ruff's mccabe check — this is how `create_app()` failed
  its own complexity gate in the first place.
- Adding a new tool's implementation inline in `tools.py` → give it its own
  `toolkits/<domain>.py`; `tools.py` only holds the registry mechanics.
- `HTTPException` raised from inside a `services/` function → services raise domain
  exceptions; only the route layer translates to HTTP.
- A route handler with business logic beyond parse-call-shape → extract to `services/`.
- Retrofitting already-small, single-responsibility modules (`fabric.py`, `db.py`, `auth.py`,
  `settings.py`) into `routes/`/`services/` just to "follow the pattern" — this convention is
  for the two surfaces that were actually growing unbounded, not a rewrite mandate.
- A function with more than ~4 positional/keyword arguments → bundle into a Pydantic model
  or dataclass instead of adding a fifth parameter.
