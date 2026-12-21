# Changelog

All notable changes to Cradle, newest first. This file is Cradle's whole version
history: each entry says what changed, why, and — from v2.0.0 — how to upgrade an
existing project, in order. (The long release notes of v2.3.1 and earlier stay in
git: at tag `v2.3.1`, `release_note.md` and `docs/released_versions/`.)

Cradle-based projects are made into a fresh git history of their own, so they can't
`git pull` new Cradle features. Bringing this file into an existing project and asking
Claude Code to reconcile it against the codebase is the supported upgrade path — see
`docs/guides/UPGRADING-CRADLE.md`.

## [Unreleased]

- **Added:** Cradle is open source under the Apache License 2.0 (`LICENSE`, `NOTICE`),
  published at <https://github.com/DarshanaSamanpura/Cradle-2.0> (`CRADLE-DECISIONS.md` #120).
- **Added:** a documentation site built with MkDocs Material from `docs/` and published to
  GitHub Pages (`mkdocs.yml`, `website/`, `.github/workflows/pages.yml`). The workflow runs only
  in the Cradle repository; a project made from Cradle may delete these three.
- **Added:** the book, *Architecting AI-Native Business Applications with Cradle 2*, as a free
  PDF on the site (`website/assets/cradle-2-architecture.pdf`), with its book page.
- **Upgrade:** nothing to do in an existing project.

## [2.4.0] - 2026-11-05

A **minor** release on the 2.0 line: chat is AG-UI (**breaking** for a project's own chat
screens and handlers), approvals and questions are answered in the chat, every person on the
chart has a buddy that may consult the Screen Assistant, and Cradle's docs are slimmed —
root `CLAUDE.md` keeps the rules and each procedure is read when it applies. Not a patch —
migrations 0040–0042, new dependencies and capabilities — so upgrade through
`docs/guides/UPGRADING-CRADLE.md`; the upgrade, in order, is below.

- **Changed (BREAKING):** chat is AG-UI (`CRADLE-DECISIONS.md` #112).
  - Each message is one AG-UI run: `POST /api/agui/seat/{seat_id}` (`org_agent:chat`),
    `POST /api/agui/screen` (the Screen Assistant, the screen in `context`
    `cradle.screen`) or, single-fabric only, `POST /api/agui/agent`. Backend
    `ag-ui-protocol==1.0.0` (`agent/agui/`), frontend `@ag-ui/client` 1.0.3.
  - Only the person's new message is read; the server keeps the conversation, scoped
    by thread to the person and the agent.
  - Each tool the agent uses streams as a tool call by name and status line, never its
    arguments or result; a fill is a `fill_form` tool call; a run that cannot go on
    ends `RUN_ERROR` with a code. The SDK's events are read with streaming off too.
  - Runs are capped in and out (`agent/agui/limits.py`): 512 KB, a 20,000-character
    message, 10 context entries, 50 answers; 20 interrupts, 8 KB of arguments on a card.
  - **Removed:** `POST /api/chat/stream`, `agent/routes/chat_routes.py` and
    `frontend/src/lib/sse.ts` — and with them a signed-in person's chat with no agent
    named. Every chat names its agent.
- **Added:** approvals and questions answered in the chat (`CRADLE-DECISIONS.md` #113).
  - An item a seat's chat run raises for the person chatting ends the run as an AG-UI
    interrupt; the next run's `resume` decides it as them, as the inbox would. The
    inbox stays the source of truth. `<InterruptCard>` renders one.
- **Added (frontend):** `lib/agui.ts` (`runChat`), `lib/chat.ts` (`useChat`),
  `components/InterruptCard.tsx`, `types/agui.ts`. The chat page talks to the
  single-user agent, or to an agent seat the person manages.
- **Security:** the `@ag-ui/client` zod advisory (GHSA-mrhx-c7xc-m3w5) and the eslint
  chain's `minimatch` are accepted in `[tool.cradle.audit] accepted_npm` to 2026-12-31,
  with their reasons; vite is 6.4.5.
- **Added:** buddies — every person on the chart has their own chat-only assistant
  (`CRADLE-DECISIONS.md` #114–#116).
  - Opened, paused, retired and reopened by Cradle (`agent/seats/buddies.py`), beneath the
    person's implicit seat; its rights are the seat the person acts in when they ask, less
    what is withheld, usable only for them; irreversible and external calls go to their
    inbox, answered in the chat. It never runs schedules or works on events, and says so.
  - Administrators: `org_buddy:switch` (on/off for a group or a person; off is a pause),
    `org_buddy:budget` (calls a day: company 300 / 50 on / off the chart, a group, a
    person), `org_buddy:withhold_group`, `org_buddy:list`, `org_buddy:list_rules` —
    `/api/org/buddies*`. A person: `buddy:chat` (`POST /api/agui/buddy`), `buddy:read`,
    `buddy:withhold` — `/api/me/buddy*`.
  - The buddy consults the Screen Assistant as an AG-UI subagent (#115): from a screen,
    once per message, as the person; its answer and fill come attributed to it. The
    Assistant panel talks to the buddy for people holding `buddy:chat`; the chat page opens
    on "Your assistant".
  - The inbox shows a buddy's items to its person in any seat they act in.
- **Removed:** Cradle's own development plans (`docs/plans/cradle/`) — they stay in git
  history and the version tags (`CRADLE-DECISIONS.md` #117). The example plans the
  `hq_report` tests read moved to `backend/tests/fixtures/plans/`. **Upgrade:** delete
  `docs/plans/cradle/` from the project; nothing a project runs reads it.

- **Removed:** `release_note.md` and `docs/released_versions/` — `CHANGELOG.md` is the one
  version history, and each 2.x entry now ends with that version's upgrade steps in order
  (`CRADLE-DECISIONS.md` #118). The long notes are in git at tag `v2.3.1`; cutting a release
  is `docs/guides/RELEASING-CRADLE.md`. **Upgrade:** delete both from the project.

- **Changed:** root `CLAUDE.md` is 26 KB, down from 75.6 KB — it keeps the rules, and each
  procedure moved, as written, into its own file read when it applies:
  `docs/protocols/AGENT-MD-RECONCILE.md`, `BRD-INTERVIEW.md`, `DEVELOPMENT-PLAN.md`,
  `CLIENT-REQUEST-INTAKE.md`, and the SDK wiring in `SDK-LINKAGE.md` (`CRADLE-DECISIONS.md`
  #119). `backend/CLAUDE.md` likewise moves its feature recipes (forms, documents, buddies,
  agents on events, invited emails, the setup assistant, every `@requires` option) to
  `docs/guides/BACKEND-RECIPES.md`. The long reference docs (`VIRTUAL-EMPLOYEES`,
  `AUTHORIZATION`, `EVENT-DRIVEN-WORK`, `INBOX`, `AGENT-RUNTIME`) open with a map of which
  section to read for what, and `CRADLE-DECISIONS.md` with its decisions by topic.
  **Upgrade:** take the new protocol files and guide; merge root `CLAUDE.md`'s "Procedures"
  section into the project's own and remove the sections it replaces.

- **Fixed:** `make cut-patch` refused every patch release, because each one bumps
  `cradle_version:` in `AGENT.md` (`docs/guides/RELEASING-CRADLE.md` step 3) and
  `AGENT.md` is project-owned. A change to that stamp alone is now left out of the patch
  — the generated script writes the project's own stamp — and any other `AGENT.md` change
  still refuses it.

### Upgrading from v2.3.1

Bring the files in as `docs/guides/UPGRADING-CRADLE.md` describes, then:

1. **Chat over AG-UI.**
   - Migrations `0040_agui_runs.sql` and `0041_run_raised_items.sql` (Cradle's sequence;
     they run at start). Both only add columns to `seat_runs`.
   - Backend: `uv sync` for `ag-ui-protocol`. A project's own `ChatHandler.respond`
     takes a fourth argument, `chat_run: ChatRun | None = None`; anything joining
     `respond()` as text keeps `str` only, since tool events now stream in both modes.
   - Frontend: `npm install` for `@ag-ui/client`. Any screen of the project's own that
     used `streamChat` or `/api/chat/stream` moves to `useChat()` with a `ChatTarget`;
     its tests mock `fetch` with AG-UI streams (`tests/agui-stream.ts`).
   - A reverse proxy keeps the streaming settings on `/api/` (`frontend/nginx.conf`).
2. **Buddies.**
   - Migration `0042_buddies.sql` (runs at start): `seat_kind` `buddy`, `positions.buddy_for`
     and `stopped_by_switch`, tables `buddy_switches`, `buddy_withheld`, `buddy_budgets`.
     The first start opens a buddy for every person on the chart.
   - `make register-functions` is already done in Cradle's `registry.json` (7 capabilities
     `org_buddy:*`, `buddy:*`). Re-run `make authz-grant` for the first administrator to
     receive `buddy:*`; grant `buddy:chat` (and `buddy:read`, `buddy:withhold` for a My
     access page) to the project's staff groups — until then the chat page lists agent
     seats as before and the panel talks to the Screen Assistant.
   - Optional settings: `BUDDIES`, `BUDDY_CALLS_PER_DAY`, `BUDDY_OUTSIDE_CALLS_PER_DAY`.
   - A project service that changes holdings or group members outside Cradle's calls
     `buddies.reconcile`; one that schedules, subscribes or delegates calls
     `buddies.refuse` (`docs/guides/BACKEND-RECIPES.md` → "Buddies"). A project's own `ChatHandler`
     sees `ChatTarget.buddy` and `ChatTarget.consult`.
   - Frontend: `ChatTarget` has `{ kind: "buddy", screen? }`; `ChatItem` `agent` items may
     carry `by`. A project's own panel or chat screen shows `by`, and its tests answer
     `/api/me/entitlements` (the chat page and panel read `buddy:chat`).
3. **The docs clean-up.** Delete `docs/plans/cradle/`, `docs/released_versions/` and
   `release_note.md`. Take the new `docs/protocols/` files (`AGENT-MD-RECONCILE.md`,
   `BRD-INTERVIEW.md`, `DEVELOPMENT-PLAN.md`, `CLIENT-REQUEST-INTAKE.md`, the SDK wiring in
   `SDK-LINKAGE.md`) and `docs/guides/BACKEND-RECIPES.md`. In `CLAUDE.md` and
   `backend/CLAUDE.md`, keep the project's own text, take Cradle's "Procedures" section and
   "Recipes" table, and drop the sections they replace.
4. **Check.** `make register-functions` shows no change to `registry.json`, then run `make check`.

## [2.3.1] - 2026-10-22

A **patch** release on the 2.0 line: every HippoDb client sends `HIPPODB_API_KEY`, which
the hosted engine now requires.

**HippoDb's API key is sent** (`docs/decisions/CRADLE-DECISIONS.md` #109).
- **Fixed:** `HIPPODB_API_KEY` was read by nothing, and the hosted engine now refuses a call
  without a key — a deployment failed at its first fabric or on every memory call. Every
  HippoDb client Cradle opens (agent sessions, `teach_corrections`, seeding) now comes from
  `agent/hippo.py` `open_client` and sends `Authorization: Bearer <key>` when the key is set;
  with none, nothing is sent and a local engine works as before.
- **Upgrading:** set `HIPPODB_API_KEY` in `backend/.env` for a hosted engine. Code that builds
  a `HippoClient` itself should call `agent.hippo.open_client(base_url, fabric, api_key)`;
  `agent.seats.lessons.hippo_client` takes the key as a second argument.

### Upgrading from v2.3.0

1. Bring in the changed files: `backend/agent/hippo.py` (new),
   `backend/agent/runtime/session.py`, `backend/agent/seats/lessons.py`,
   `backend/agent/server.py`, `backend/scripts/seed_load.py`, `backend/tests/test_hippo.py`
   (new) and the docs. In git, cherry-pick the fix commit with `-x`
   (`docs/guides/UPGRADING-CRADLE.md`).
2. Set `HIPPODB_API_KEY` in `backend/.env` for a hosted engine.
3. Code the project wrote that builds a `HippoClient` itself calls
   `agent.hippo.open_client(base_url, fabric, settings.hippodb_api_key)` instead —
   `tests/test_hippo.py` names any that remain.
4. Run `make check`.

## [2.3.0] - 2026-10-22

A **minor** release on the 2.0 line: the documents a seat knows are searched from an
index in the app database, not loaded into HippoDb. Not a patch — migrations 0035–0036,
pgvector in production and a new dev database image — so upgrade through
`docs/guides/UPGRADING-CRADLE.md`; the upgrade, in order, is below.

**Documents a seat knows are searched, not remembered** (`docs/decisions/CRADLE-DECISIONS.md`
#107; replaces #103's loading).
- **Fixed:** the Screen Assistant's help never reached the model — HippoDb's `/think`
  returns a concept's facts but not its description, where each section's text was, and
  the `seat_documents` job wrote into fabrics not yet created.
- **New:** the `document_index` job keeps each section of the documents
  `agent/knowledge.py` names in `document_sections`, in the app's PostgreSQL with
  pgvector, embedded by `EMBEDDING_MODEL` (default `openai/text-embedding-3-small`). A
  seat that knows documents has `search_documents` and `read_document`, always on and
  limited to its own documents; without a model a search returns the contents. The Screen
  Assistant is told to search the manual first. AGENT.md §7 → Models gains an Embeddings
  row.
- **Upgrading:** production PostgreSQL needs the pgvector extension (migration 0035; an
  administrator may have to create it). Dev and test PostgreSQL is now
  `pgvector/pgvector:pg17` with `--locale=C.UTF-8` — recreate an old dev volume, or run
  `REINDEX DATABASE` once. Set `EMBEDDING_MODEL`. Migration 0036 drops `seat_documents`.
  `docs/guides/UPGRADING-CRADLE.md` → "Document search (v2.3.0)".
- **Looked up, never remembered** (#108): both document tools, and the Screen
  Assistant's fixed memory rule, say to remember at most which section answered, never
  its text. `ScreenDescription.menu` is `None` when a screen sends none, and the
  assistant no longer calls a missing menu empty — keep sending `menu` from every page.

**Docs brought up to date.** `VIRTUAL-EMPLOYEES.md` describes corrections as built (#96,
#97); `README.md` counts eleven hardening tasks; `AUTHORIZATION.md` §2 says a position is a
principal in the database though it never calls anything.

### Upgrading from v2.2.0

Bring the files in as `docs/guides/UPGRADING-CRADLE.md` describes, then:

1. **pgvector in production.** Migration 0035 runs `CREATE EXTENSION IF NOT EXISTS
   vector`. If the app's database user may not create extensions, an administrator runs
   `CREATE EXTENSION vector;` once in the app's database first.
2. **The dev database.** `docker-compose.dev.yml` runs `pgvector/pgvector:pg17` with
   `--locale=C.UTF-8`. Recreate an old dev volume (`down -v` deletes the dev data) or run
   `REINDEX DATABASE cradle_agent;` once.
3. **Settings.** Set `EMBEDDING_MODEL` in `backend/.env`, with that provider's key, and
   add the Embeddings row to AGENT.md §7 → Models.
4. **Migrations.** `0035`–`0036` run at startup; 0036 drops `seat_documents`. The `HELP`
   concepts v2.2.0 wrote into fabrics stay there, unused.
5. **Code the project replaced.** A replaced chat or seat handler adds the tools with
   `agent.runtime.document_tools.for_seat(seat_id, embedder)`; a replaced Screen Assistant
   prompt says to search the manual first and carries the looked-up rule
   (`agent/runtime/prompts.py`).
6. **Screens.** Send `menu` in every screen's description.
7. **Check.** Run `make check`.

## [2.2.0] - 2026-10-21

A **minor** release on the 2.0 line: agents told their seat, recorded, capped and
stoppable; people's corrections teach them; the Screen Assistant beside every screen,
reading only what the person asking may see; memory instructions per agent seat. Not a
patch — every list endpoint is paged (**breaking**), with migrations 0019–0034 and new
capabilities — so upgrade through `docs/guides/UPGRADING-CRADLE.md`; the upgrade, in order, is
below.

**Memory instructions, per agent seat** (`docs/decisions/CRADLE-DECISIONS.md` #106).
- **New:** each agent seat has its own memory instructions beside its job, in four parts
  — Remember, Never remember, Link it to, Look first — set by its manager
  (`PUT /api/org/agents/{id}/memory`, `org_agent:set_memory`) and read by the agent on
  every turn under `## What you remember`; the Briefing returns them as `memory`. The
  setup assistant drafts them — a `memory` proposal in the setup conversation, or Suggest
  (`POST …/memory/draft`, `org_agent:draft_memory`, saved nowhere) — linking only to the
  kinds your anchors declare. Frontend: `<MemoryField>`, `lib/memory.ts`, and
  `ProposalCard`/`applyProposals` handle a `memory` proposal.
- **Upgrading:** migration 0034 adds `positions.memory` (null: none agreed — the agent is
  told to keep only what its job plainly needs and ask). Grant `org_agent:set_memory` and
  `org_agent:draft_memory` to the groups that manage agent seats, and run
  `make register-functions`. A replaced seat handler or prompt must carry `{memory}`
  (`seat_prompt`, `screen_prompt`); a replaced setup assistant should offer `memory`
  proposals (`SetupContext` gains `memory`, `anchors`, `open_loops`, `gap_topics`).
  `AgentSeat` and `AgentSeatBriefing` gain `memory`; a `switch` over `SetupProposal`
  kinds needs a `memory` case. Turn AGENT.md §6's memory rules into each agent's drafts,
  approved per agent, and set them in your seat script with `set_agent_memory`.

**"Not permitted" said plainly** (`docs/decisions/CRADLE-DECISIONS.md` #105; screen
awareness).
- **New:** the Screen Assistant is told on every turn what the person asking may not see
  (`agent/screens/access.py`: lookups they may not use, the records they are limited to,
  hidden fields) and to say so — never "none" for what may only be out of their sight,
  never a guessed value. Asking or undoing without `org_screen_assistant:ask` is refused
  with "You don't have access to the Assistant yet…" instead of a capability key.

**The Screen Assistant reads for the person asking** (`docs/decisions/CRADLE-DECISIONS.md`
#104; screen awareness).
- **Changed:** on a screen turn every tool call runs as the Screen Assistant *for the
  person asking* — only what both may, capabilities, rows and columns, at the gate. Its
  capabilities are the reads behind the declared forms' tools; nothing is delegated to
  it, and delegating to it is refused. Undo comes with asking.
- **Upgrading:** migration 0033 revokes the delegations #101 made to Screen Assistants
  and adds `audit_log.on_behalf_of`. `org_screen_assistant:undo_fill` is retired — grant
  `org_screen_assistant:ask` only. Do not widen a System Administrator's groups for the
  forms. `Principal` gains `on_behalf_of`; the event header's actor gains `on_behalf_of`.

**The Assistant panel — frontend building blocks** (screen awareness; #99–#102).
- **New:** `<ScreenProvider>` and `<AssistantPanel>` (`frontend/src/components/`), and
  `lib/screen.ts`: `useScreenDescription` (a page describes itself), `useFillableForm`
  (a form accepts a fill, tracks what the person typed, tints filled fields with
  `FILLED_CLASS`, gives `fillId` for the save and `undoFill()`). `streamChat` takes
  `{ screen }` and handles `onFill` and `onRefused`; types in `types/screen.ts`.
- **Upgrading:** a preset may set `--ds-fill`, the tint on a filled field (default: the
  accent at 12% over the surface). Put `<ScreenProvider>` around the signed-in routes and
  `<AssistantPanel>` inside it (`VIRTUAL-EMPLOYEES-FRONTEND.md` → "The Assistant panel").

**Documents in a seat's memory** (`docs/decisions/CRADLE-DECISIONS.md` #103; screen
awareness).
- **New:** a project names the documents a kind of seat knows in its own
  `agent/knowledge.py` (`KNOWLEDGE = {"screen_assistant": ["docs/manual"]}`). The
  `seat_documents` job loads them by section into each such seat's fabric, reloads a
  changed section and supersedes a removed one. The Screen Assistant's help recalls them.
- **Upgrading:** migration 0032 adds `seat_documents`. `KNOWLEDGE_ROOT` says where the
  documents are read from; a container that copies only `backend/` must set it.

**What people change in a fill is a lesson** (`docs/decisions/CRADLE-DECISIONS.md` #102;
screen awareness).
- **New:** a project's save calls `agent.screens.submit.record_submit(principal, fill_id,
  submitted)` inside its own transaction. Every field the person changed from what the
  Screen Assistant filled is kept as a correction; all but the form's `never_teach` are
  taught to it — on that form's turns at once, and to its memory by `teach_corrections`.
- **Upgrading:** migration 0031 lets a correction come from a fill (`seat_corrections`
  gains `fill_id`, `form_id`, `untaught`; `item_id` and `capability` become nullable).
  `GET /api/org/agents/{id}/corrections` items gain `fill_id`, `form_id` and `untaught`,
  and `item_id` is null for a fill's correction.

**Forms declare their tools** (`docs/decisions/CRADLE-DECISIONS.md` #101; screen
awareness).
- **New:** a project declares each form the Screen Assistant may fill —
  `register_form(Form(id, title, tools, fields, opens_with, never_teach))` in a module of
  `agent/screens/`, found at startup. On a declared form the person may open, the
  assistant has only that form's read tools and `fill_form`; anywhere else it only helps,
  linking to screens in the person's menu. The form's tools are delegated to it from the
  System Administrator's seat.
- **Upgrading:** startup refuses a form whose tool writes, is unknown, or whose
  `opens_with` is not a capability. A screen naming an undeclared form no longer gets
  `fill_form`. `ChatTarget` gains `form_id`; `screen_prompt`'s `fills` became `form_title`.

**The Screen Assistant fills the open form** (`docs/decisions/CRADLE-DECISIONS.md` #100;
screen awareness).
- **New:** `POST /api/chat/stream`'s `screen` is now a validated screen description (the
  page, the record, the open form's fields, the menu); the model reads it as data. With a
  form open, the Screen Assistant's `fill_form` fills only that form's fields, never one
  the person typed unless asked, and the stream carries `{"type": "fill", "fill_id",
  "form_id", "fields"}` for the screen to apply. `POST /api/screen/fills/{id}/undo` takes
  it back. A `ChatHandler` may now yield `StreamEvent`s beside text.
- **Upgrading:** migration 0030 adds `screen_fills`. Grant
  `org_screen_assistant:undo_fill` beside `org_screen_assistant:ask` (or
  `org_screen_assistant:*`). A project's own `ChatHandler` that joins `run_turn`'s chunks
  keeps only `str` ones.

**The Screen Assistant** (`docs/decisions/CRADLE-DECISIONS.md` #99; screen awareness).
- **New:** every company gets one agent seat of kind `screen_assistant` beneath its
  System Administrator, opened by Cradle (startup, import, a moved mark): read only, never
  woken, never retired. `org_screen_assistant:ask` lets a person talk to it — a chat
  message carrying `screen` goes to it — in a session of their own, kept out of the
  shared conversation log. Chat runs record who asked; seat activity has `by_person`.
- **Upgrading:** migration 0029 runs at startup and opens one per company with a System
  Administrator. Grant `org_screen_assistant:ask` to the groups that should see the
  panel. `SCREEN_ASSISTANT=false` turns it off; `SCREEN_ASSISTANT_CALLS_PER_DAY` sets the
  budget a new one gets.

**Every chart has a System Administrator** (`docs/decisions/CRADLE-DECISIONS.md` #98;
screen awareness).
- **New:** one human position per company is marked System Administrator
  (`system_administrator` on the chart); `PUT /api/org/positions/{id}/system-administrator`
  (`org_position:mark_system_administrator`) moves the mark, and the marked position is
  not retired. The ten built-in templates are version 2, each with a *System
  Administrator* under its root.
- **Upgrading:** migration 0028 runs at startup. A project's own templates must mark
  exactly one human position `"system_administrator": true`, or they no longer load.
  A company imported before has no mark until someone with the new capability marks
  one.

**Corrections taught** (`docs/decisions/CRADLE-DECISIONS.md` #97; stage C).
- **New:** an agent seat's turns carry `## What people corrected` — its five newest
  lessons — and the `teach_corrections` job writes every lesson into the seat's HippoDb
  fabric. A withdrawn lesson leaves the briefing at once and is marked withdrawn in the
  fabric. `GET …/briefing` returns `lessons`.
- **Upgrading:** migration 0027 runs at startup. A project's own seat prompt must carry
  `{lessons}` if it replaces `seat_prompt` (`agent/runtime/prompts.py`).

**Corrections kept** (`docs/decisions/CRADLE-DECISIONS.md` #96; stage C).
- **New:** when a person approves an agent's proposal after changing it, the change is
  kept (`seat_corrections`): fields, before and after, their words, who.
  - Taught to the agent by default (stage C's next step); the decision takes
    `teach: false` for a one-off, and `@requires(..., learns=False)` marks capabilities
    whose corrections are never lessons.
  - `GET /api/org/agents/{id}/corrections` (`org_agent:list_corrections`) and
    `POST …/corrections/{cid}/withdraw` (`org_agent:withdraw_correction`).
- **Upgrading:** migration 0026 runs at startup. Grant the two capabilities, declare
  `learns=False` where a correction is about the case only, and add "Teach the agent
  this" and the corrections list to your screens.

**Pre-approval under a rule** (`docs/decisions/CRADLE-DECISIONS.md` #95; stage C).
- **New:** pre-authorizing an agent's external capability may carry a rule — a condition
  in the limits' language with its sentence, e.g. "up to 100,000, to a supplier bought
  from before". The agent acts without asking only while it holds; otherwise a person
  confirms, as before.
  - A rule never lifts a limit, and `irreversible` is never pre-approved.
  - Every call run under a rule is recorded (`preapproved_calls`) and shown on the case
    view as `preapproved_by`; the agent, the seat detail, the process map and the dry run
    name the rule.
- **Upgrading:** migration 0025 runs at startup; existing pre-authorizations keep meaning
  "always". Write the `@fact`s your rules need, and add the rule to the screen that sets
  pre-authorization (`docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md`).

**Would this be allowed? — a dry run of an agent's call** (`docs/decisions/CRADLE-DECISIONS.md` #94; stage C).
- **New:** `POST /api/org/agents/{id}/dry-run` (`org_agent:dry_run`) with a capability and its
  arguments answers allowed, needs approval (and by whom), refused or stopped, and why.
  - It is the gate's own answer: the checks are shared with the real call (`limits.assess`).
  - Nothing is done, counted or sent.
  - People ask it; agents have no such tool.
- **Upgrading:** grant `org_agent:dry_run` to whichever groups manage agents, run
  `make register-functions`, and add the question to the agent and approval screens
  (`docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md`).

**One agent cannot flood the bus** (`docs/decisions/CRADLE-DECISIONS.md` #93; stage B).
- **New:** each agent seat's writes are counted per minute.
  - Past `AGENT_EVENTS_PER_MINUTE` (60) the gate refuses the next one before it runs,
    and the owner gets one `budget` item an hour.
  - In the 3rd refused minute within an hour (`AGENT_EVENTS_BREAKER`), Cradle stops
    the seat with its stop switch (#92) until a person resumes it.
  - Counted per process.
- **Upgrading:** nothing to do. Lower or raise the limit in `.env`; 0 turns it off.

**Stop switches for an agent seat and a whole tenant** (`docs/decisions/CRADLE-DECISIONS.md` #92; stage B).
- **New:** stopping an agent, which nothing is deleted by and resuming undoes.
  - `POST /api/org/agents/{id}/stop` `{reason}` and `…/resume`
    (`org_agent:stop`, `org_agent:resume`) stop or resume one seat.
  - `POST /api/org/tenant/agents/stop` `{reason}` and `…/resume`
    (`org_tenant:stop_agents`, `org_tenant:resume_agents`) stop or resume every agent
    in your tenant.
  - The two are separate flags, so resuming the tenant leaves a hand-stopped seat
    stopped.
  - A stop holds within one model round: no routing, sweeping, schedules, runs,
    model rounds, tool calls or model-backed chat.
  - Seat detail shows `stop` (who, why, since when).
- **Upgrading:** take the commit, then run `make register-functions`. Migration 0024
  applies at startup.
  - Grant the seat switches to managers and the tenant switches to administrators.

**Pile cases that keep producing nothing back off** (`docs/decisions/CRADLE-DECISIONS.md` #91; stage B).
- **Changed:** the sweep's wait after a run now grows for a case whose runs keep
  doing nothing.
  - A sweep run that writes nothing doubles how long the sweep then leaves the case
    alone, up to `SEAT_SWEEP_BACKOFF_MAX_HOURS` (24).
  - A write, or an event about the case, starts it over.
  - Stuck alarms are unchanged.
- **Upgrading:** migration 0023 applies at startup. Nothing to declare.

**A compute budget that stops an agent at its cap** (`docs/decisions/CRADLE-DECISIONS.md` #90; stage B).
- **New:** a built-in ledger metric `tokens`. Every model round of an agent seat's
  run adds its tokens, and it is capped with `set_budget` like any metric.
  - **At the cap the seat stops (the default).** No new run, no further model round,
    a chat answer without a model call, gate refusals, and one `budget` item to its
    owner.
  - `COMPUTE_AT_CAP=measure` makes the application measure instead.
  - A seat's own choice overrides the application's: `PUT /api/org/agents/{id}/compute-at-cap`
    (`org_agent:set_compute_policy`).
  - The agent is told which applies.
  - `tokens`, like `calls`, cannot be declared by a capability.
- **Upgrading:** take the commit, then run `make register-functions`. Migration 0022
  applies at startup.
  - Set `tokens` caps where you want them; with no cap nothing stops.
  - Grant `org_agent:set_compute_policy` only if administrators may override the
    application's choice.

**Every agent run is recorded** (`docs/decisions/CRADLE-DECISIONS.md` #89; stage B of the pilot's agents review).
- **New:** a `seat_runs` row for every wake of an agent seat (event, schedule, pile) and
  every chat turn with one.
  - Each row says why it ran, how it ended, and what it used: model rounds, tokens,
    tool calls and writes.
  - `GET /api/org/agents/{seat_id}/activity?days=` (`org_agent:read_activity`) sums it
    per day and trigger.
  - `GET /api/org/agents/{seat_id}/runs` (`org_agent:list_runs`) pages the runs.
  - Kept `SEAT_RUNS_KEEP_DAYS` (30).
- **Upgrading:** take the commit, then run `make register-functions`. Migration 0021
  applies at startup.
  - Grant the two capabilities to the groups that manage agent seats.
  - A handler of your own that runs turns through `open_session`/`run_turn` and
    `work.call` is counted without changes.

**An agent reports what is missing, once** (`docs/decisions/CRADLE-DECISIONS.md` #88; stage A of the pilot's agents review).
- **New:** the platform tool `report_gap` (`inbox:report_gap`, held by every agent).
  - An agent reports something its work needs that its world lacks as a `gap` inbox
    item to its owner.
  - The item moves up the chart on the owner's deadline, like any item.
  - A repeat is counted (`times_raised`), not repeated.
  - A gap never parks the case it was reported on.
  - A project may declare gap topics with `declare_gap(topic, description)`. Agents
    are told the topics, and each topic keeps one open item per owner.
  - Inbox items gain `times_raised` and `topic`.
- **Upgrading:** take the commit, then run `make register-functions`. Migration 0020
  applies at startup.
  - Declare the gap topics your agents may meet, beside your piles.
  - Show `topic` and `times_raised` on `gap` items in your inbox screens.

**An agent is told what it is waiting on** (`docs/decisions/CRADLE-DECISIONS.md` #87; stage A of the pilot's agents review).
- **New:** every agent seat's turn also carries a `## What you are waiting on`
  section, read from what is already recorded:
  - the open inbox items the seat raised;
  - the cases waiting on someone outside;
  - its own schedules.

  The case it was woken for comes first, and the agent is told not to repeat any of it.
- **New:** `GET /api/org/agents/{seat_id}/briefing` (`org_agent:read_briefing`) shows a
  manager both sections exactly as the agent reads them.
- **Upgrading:** take the commit, then run `make register-functions`.
  - Grant `org_agent:read_briefing` to the groups that read agent seats; the first
    administrator receives it with the other `org_` keys.
  - File an agent's questions, waits and schedules under the case they belong to
    (`case_ref`), so each one is listed against that case.

**An agent is told what it may do** (`docs/decisions/CRADLE-DECISIONS.md` #86; stage A of the pilot's agents review).
- **New:** every agent seat's turn starts with a `## What you may do` section built from
  the database on that turn, never hand-written. It covers:
  - its tools, each with its limits in the words the manager approved;
  - what goes to its owner first, and what is pre-authorized;
  - fields and records it cannot see;
  - each budget's use and what is left.

  A kept chat session is told a changed limit on its next message.
- **Upgrading:** take the commit; nothing to run.
  - Drop permission wording from your seats' job descriptions: the agent is now told
    its permissions directly, so a restated one can only go stale.
  - Write each condition's description as the sentence a person would say.
  - A handler that builds its own prompt passes `SeatContext` in its `SessionSpec`
    and keeps `{authority}` in its prompt (`AGENT-RUNTIME.md`).

**An agent asks about a case once** (`docs/decisions/CRADLE-DECISIONS.md` #85; the pilot's F44).
- **Fix:** `ask_owner` opened a new inbox question on every call, so an agent woken again
  on a case it had already asked about asked again, and its owner got the same question
  over and over. Now a seat has at most one open question per case: asking again adds to
  it (a message, and a proposal as its next version) and returns the same `id` with
  `already_open: true` and a note telling the agent to wait. A question with no case is
  unchanged.
- **Upgrading:** take the commit; nothing to run. File an agent's questions under the
  record they are about (`case_ref`), so related questions share a case.

**A person's own chat says what it cannot do** (`docs/decisions/CRADLE-DECISIONS.md` #84; the pilot's F43).
- **Fix:** a person's own chat, which has memory tools only, was never told so, and answered
  questions about records as an assistant outside the system, offering reminders it cannot
  send. Its prompt now says it cannot see or change records and runs no schedules, and
  points the person to their agents where they have any.
- **Upgrading:** take the commit; nothing to run. A project with its own personal prompt
  should say the same.

**A slow first seeding is not repeated** (`docs/decisions/CRADLE-DECISIONS.md` #83; the pilot's F42).
- **Fix:** when an agent's first seeding of its fabric outlasted `SDK_INIT_TIMEOUT_S`, the
  build timed out but the seeding went on unrecorded, so every later wake started another,
  sometimes beside one still running. Now a fabric has at most one seeding at a time: later
  opens wait for it, a timeout cancels only the waiting, and the seeding is recorded when it
  finishes. A failed seeding is still tried again by the next open.
- **Upgrading:** take the commit; nothing to run. A project that replaced
  `agent/runtime/session.py` should keep the same guarantee.

**A new position starts with its manager's restrictions** (`docs/decisions/CRADLE-DECISIONS.md` #82; the pilot's H4).
- A human position opened beneath another — `POST /api/org/positions`, or a template imported
  beneath a seat — gets a copy of the row and column restrictions the seat above holds in its
  own name. The parent's groups' restrictions are not copied: they come with groups. A copy, not
  a link: a move, or a later change to the parent, leaves it as it is. The response of
  `POST /api/org/positions` gains `restrictions`, the number copied (registry regenerated).
- **Upgrading:** take the commit; run `make register-functions` if your registry differs.
  Positions that already exist are not changed: give them their restrictions as before.

**A restricted manager can fill a seat restricted like them** (`docs/decisions/CRADLE-DECISIONS.md` #81; the pilot's F41).
- **Fix:** appointing a person to a seat, and adding a member to a group, judged each group
  alone against the caller's reach. A manager filtered to one branch was refused a seat in that
  branch whenever the filter sat on the seat rather than on its group, though the appointee
  would get only that branch's rows. Both now judge the group as narrowed by the member's own
  restrictions. A seat or member without the filter is still refused.
- **Upgrading:** take the commit; nothing to run.

**Line endings are not a migration edit** (`docs/decisions/CRADLE-DECISIONS.md` #80; the pilot's F40).
- **Fix:** a migration's checksum hashed its raw bytes, so a database migrated from a CRLF
  working copy refused to start from an LF checkout of the same commit ("changed after it was
  applied"). The checksum now reads CRLF as LF; a ledger holding the CRLF or raw-bytes checksum
  still matches and is restamped once, at startup. A real edit is still refused.
- **Upgrading:** take the commit; nothing to run. Never edit `schema_migrations` by hand for this.

**Every list is paged** (`docs/decisions/CRADLE-DECISIONS.md` #78; the pilot's F37). **Breaking:** each
list endpoint's body changes from a JSON array to `{"items": [...], "next_cursor": str | null}`.
- Paged, with `?limit=` (default 50, at most 200) and `?cursor=`: `/api/admin/principals`
  (adds `total`; without `q` lists everyone — it used to stop silently at 50),
  `/api/admin/groups`, `/api/admin/invitations` (was capped at 200), `/api/admin/capabilities`
  and `/api/admin/events` (both gain `?q=` on key or description), `/api/admin/tools`,
  `/api/org/agents`, `/api/org/agents/{seat_id}/schedules`, `/api/org/templates`, `/api/inbox`
  (adds `total`). Not paged: `/api/me/seats`, `/api/org/spend`, `/api/process/bottlenecks`,
  `/api/org/chart`, `/api/process/map`.
- A malformed cursor is 422. Paging is keyset: rows added meanwhile never repeat or skip one.
- `agent/paging.py` and `agent/routes/_paging.py` for a project's own lists (`backend/CLAUDE.md`
  → "Lists are paged"). The agent tool `list_my_schedules` returns a page.
- Frontend: `lib/paging.ts` (`usePagedList`, `Page<T>`); `useInbox` and `useSchedules` return a
  paged list (`items`, `total`, `hasMore`, `loadMore`). Rule F12 in `FRONTEND-CONFORMANCE.md`.
  `AUTHZ-FRONTEND.md`: People is a list a page at a time with search on top.
- **Upgrading:** every screen or script reading one of these endpoints reads `.items` and offers
  the next page — `usePagedList` does both. Project tests that read them change the same way.

**Finding a person to appoint** (`docs/decisions/CRADLE-DECISIONS.md` #79; the pilot's F38).
- `GET /api/org/people?q=` (`org_holder:find`): the tenant's people, paged, with the positions
  they hold and never their groups, for the Appoint dialog — so a manager who may appoint needs
  no `authz_principal:list`. Refused without a seat. Type `Person` in `types/org.ts`.
- **Upgrading:** `make register-functions`; grant `org_holder:find` wherever `org_holder:appoint`
  is granted, and point the Appoint dialog at it.

**Upgrading by git** (`docs/decisions/CRADLE-DECISIONS.md` #77).
- `docs/guides/UPGRADING-CRADLE.md` opens with taking Cradle's commits by `git cherry-pick -x` on an
  upgrade branch, with conflict rules (project's side in its own files, Cradle's in Cradle-owned
  files, `registry.json` regenerated, an unexpected Cradle-file conflict treated as drift).
  Reconciling from the version history remains for projects that cannot reach Cradle's repository.

**An approved outside call runs with nothing held** (`docs/decisions/CRADLE-DECISIONS.md` #76).
- **Fix:** approving an inbox item — by button or by message — whose capability is `outside`
  (every `external` one) ran the email or model call inside the decision's transaction, holding
  a pool connection and the item's row lock, against #47 and #63. Now the decision commits first,
  marking the item `running_since`; the call runs with nothing held; a short transaction records it.
- While an item is running it cannot be approved or corrected again, and the agent cannot revise
  its proposal; reject and take over still work. `GET /api/inbox/{id}` returns `running_since`.
- `inbox:decide` and `inbox:message` are declared `outside=True` (registry regenerated).
- Migration `0019_inbox_running`.
- **Upgrading:** take the commit; run `make register-functions` if your registry differs. Nothing
  to change in a project, unless its own code relied on an approved external call rolling back
  with the decision — it no longer can.

### Upgrading from v2.1.0

Take Cradle's commits on an upgrade branch (`UPGRADING-CRADLE.md`), or copy the files
it lists and reconcile with Claude Code. The steps that need doing, in order:

1. **Org templates first.** Mark exactly one human position
   `"system_administrator": true` in each of the project's own templates — without it
   they no longer load (#98). A company imported before has no mark until someone with
   `org_position:mark_system_administrator` sets one.
2. **Migrations.** `0019`–`0034` run at startup. Nothing to do by hand; existing
   pre-authorizations keep meaning "always" (#95).
3. **Paged lists (breaking).** Every screen, script and test reading a list endpoint reads
   `.items` and offers the next page — `usePagedList` does both (#78).
4. **Code the project replaced.** A replaced seat prompt carries `{authority}`,
   `{open_loops}`, `{lessons}` and `{memory}` and passes `SeatContext` (#86, #87, #97,
   #106); a replaced personal prompt says what that chat cannot do (#84); a replaced
   `session.py` keeps the seed-once guarantee (#83); a `ChatHandler` joining `run_turn`'s
   chunks keeps only `str` ones (#100); a replaced setup assistant offers `memory`
   proposals (#106). Frontend: a `switch` over `SetupProposal` kinds needs `memory`.
5. **Capabilities.** Run `make register-functions` and commit `registry.json`. Grant to the
   groups that manage agent seats: `org_agent:read_briefing`, `org_agent:list_runs`,
   `org_agent:read_activity`, `org_agent:stop`, `org_agent:resume`, `org_agent:dry_run`,
   `org_agent:list_corrections`, `org_agent:withdraw_correction`, `org_agent:set_memory`,
   `org_agent:draft_memory` (and `org_agent:set_compute_policy` only if administrators may
   override the application's choice). Grant `org_holder:find` wherever
   `org_holder:appoint` is; `org_tenant:stop_agents`, `org_tenant:resume_agents` and
   `org_position:mark_system_administrator` to administrators;
   `org_screen_assistant:ask` to the groups that should see the Assistant panel. Agents
   hold `inbox:report_gap` already.
6. **Declarations.** Declare gap topics beside piles (#88); mark capabilities whose
   corrections are about the case only `learns=False` (#96); write the `@fact`s rules need
   (#95); declare forms with `register_form` and call `record_submit` in their saves
   (#101, #102); name documents in `agent/knowledge.py` (#103); turn AGENT.md §6's memory
   rules into each agent's memory instructions, approved per agent, set with
   `set_agent_memory` (#106).
7. **Settings.** `AGENT_EVENTS_PER_MINUTE` (#93); `SCREEN_ASSISTANT` and
   `SCREEN_ASSISTANT_CALLS_PER_DAY` (#99); `KNOWLEDGE_ROOT` where a container copies only
   `backend/` (#103).
8. **Screens.** Following `VIRTUAL-EMPLOYEES-FRONTEND.md`: `<ScreenProvider>` around the
   signed-in routes with `<AssistantPanel>` inside (a preset may set `--ds-fill`); on the
   agent seat page the Briefing, activity and runs, stop and resume, the dry run,
   corrections, the pre-approval rule and `<MemoryField>`.
9. **Check.** Run `make check`.

## [2.1.0] - 2026-10-12

A **minor** release on the 2.0 line: every gap a pilot project found building on
v2.0.0, fixed, plus a reference agent runtime, scheduled work, tenants and the
organization's clock. Not a patch — it adds AGENT.md subsections and migrations and
moves `docs/plans/` files — so upgrade through `docs/guides/UPGRADING-CRADLE.md`;
the upgrade, in order, is below.

**AGENT.md knows about the organization and its agents** (`docs/decisions/CRADLE-DECISIONS.md` #42).
- New required subsections: `§3 → Organization and agents` (starting org chart and agent
  seats), `§7 → Models`, `§10 → Roles and groups`, `§10 → Change policy`; §10 asks for audit
  retention. §14 gains Q7–Q10.
- The `networked` front-matter key and §7's "Networking: disabled" lock are gone.
- `make audit-agent-md` reports each missing subsection once its section is past 🔴, and a 🔴
  subsection no longer hides a missing sibling.
- **Upgrading:** run `make audit-agent-md`. A project with §3, §7 or §10 filled in is told which
  subsections to add; add each with a 🔴 status line and let the next interview fill it. A
  locked project stops and asks first (CLAUDE.md, Step 0).

**The interview proposes the organization and its agents** (`docs/decisions/CRADLE-DECISIONS.md` #43).
- CLAUDE.md's interview gains a dimension in which Claude Code drafts the starting chart and agents
  for the developer to correct; dimension 6 drops "networking (default no)".
- `docs/guides/BRD-AUTHORIZATION-QUESTIONS.md` asks about the organization, agents, limits, budgets
  and who changes them (Q7–Q10); Q6 is ask-first by default; audit retention is asked in days.
  Luthen Analyst's maintainers should pick these up.
- The prompt cookbook's hard-gate recipe uses risk classes and grants instead of a route check.

**`make init` sets up a per-user project** (`docs/decisions/CRADLE-DECISIONS.md` #44).
- Per-user is the default, with the reason shown; single-fabric remains an explicit choice.
- Per-user projects get a random `JWT_SECRET` (an existing one is never replaced) and are asked for
  audit retention, written to `AUDIT_RETENTION_DAYS` and AGENT.md §10. The wizard ends by pointing
  at `make authz-grant`.
- **Fix:** the wizard wrote its fabric-strategy line into §6 instead of §7.
- Model defaults: `MODEL=anthropic/claude-opus-5-5` (`.env.example`, `settings.py`); the routing
  example uses `anthropic/claude-haiku-4-5` as its cheap model. Set `MODEL` explicitly to keep another.
- **Upgrading:** nothing to run. A project still on the placeholder `JWT_SECRET` should set a real
  one now; startup will refuse it in a later release.

**A reference agent runtime: agents chat and agent seats work, out of the box** (`docs/decisions/CRADLE-DECISIONS.md` #45,
`docs/reference/AGENT-RUNTIME.md`).
- With a provider key set, chat runs on the reference handler and agent seats on the reference seat
  handler (`backend/agent/runtime/`), both on the SDK's `BaseAgent`, with the SDK-LINKAGE safeguards.
- `POST /api/chat/stream` takes an optional `agent_seat_id`: the person talks to one of their agent
  seats, which acts as itself — its delegations, limits and risk gate — on its own fabric. New
  capability `org_agent:chat`. Without a seat, the person talks to their own memory.
- New settings `SEAT_MODEL`, `SDK_INIT_TIMEOUT_S`, `CHAT_TURN_TIMEOUT_S`, `SEAT_RUN_TIMEOUT_S`,
  `LLM_CALL_TIMEOUT_S`. `seed_load.run` accepts `fabric=`.
- **Behaviour change:** `ChatHandler.respond` gains an optional third parameter `target`. A project's
  own handler keeps working for plain chat; it receives a `ChatTarget` only when a request names a seat.
- **Upgrading:** re-run `make authz-grant EMAIL=...` for each administrator (adds `org_agent:chat`)
  and grant it to the groups whose people manage agents; run `make register-functions`. A project that
  replaced `_make_sdk_handler` keeps its handler; to adopt the reference, take the template's
  `agent/chat.py` and `agent/runtime/` instead.
  A project that installs its own seat handler is never overridden.
- `make audit` Task 3 no longer counts the SDK's `conversation_id=` keyword as a titled conversation.

**Setup by conversation and approval by message work out of the box** (`docs/decisions/CRADLE-DECISIONS.md` #46).
- With a provider key set, startup also installs a reference setup assistant and approval classifier
  (`agent/runtime/assistants.py`), on `SETUP_ASSISTANT_MODEL` and `APPROVAL_CLASSIFIER_MODEL`. A project's
  own, installed at import, is never replaced. `approval_classifier.installed()` is new.
- `make audit` prints agent-runtime notes (never failures): no provider key in a per-user project, and
  each plug-in point the project replaced.
- `docs/reference/AGENT-RUNTIME.md` covers all four plug-in points.
- **Upgrading:** nothing to run. A project that installed its own assistant or classifier keeps it.

**No database connection, lock or snapshot is held while a model answers** (`docs/decisions/CRADLE-DECISIONS.md` #47).
- A unit of work takes its connection on first use; `transactions.holds_connection()` says whether it has.
- The setup conversation reads the seat and checks the proposal in two short transactions, with the
  assistant's model call between them.
- **Fix:** approval by message no longer holds the inbox item's row lock while the classifier runs —
  a button decision, the agent's reply or the deadline job no longer wait on the model.
- **Behaviour change:** a message is classified before the item is checked, so a message on a closed
  item still costs one classifier call.
- **Upgrading:** a project's own service that calls a model inside `@transactional` should call it
  before its first query, or between two transactions.

**Plans build the organization, its agents and their screens** (`docs/decisions/CRADLE-DECISIONS.md` #48).
- `docs/templates/development-plan-template.md` carries five `(mandatory)` major tasks for per-user
  projects — roles and groups, organization and agents, agent runtime, screens, hardening — and a
  worked example. CLAUDE.md's Step 1 requires them.
- `make org-import EMAIL=… TEMPLATE=…` imports the project's starting org chart once, as the
  administrator, and binds each position to its groups; re-run it after creating missing groups.
- `streamChat(token, text, handlers, { agentSeatId })` talks to an agent seat; the virtual employee
  frontend guide and workflow 06 add the "Talking to an agent" screen.
- **Upgrading:** for a project already running, write its chart as an org template and run
  `make org-import` only if the chart is empty; otherwise the database is already the live chart.

**Gates run everywhere, on every push** (`docs/decisions/CRADLE-DECISIONS.md` #49).
- `make check` / `check.bat`: every gate, fast to slow. Bitbucket Pipelines runs the same gate on every push
  and pull request, beside the Luthen HQ sync, and before the release announce on main.
- `.gitattributes`: LF everywhere (CRLF for Windows scripts).
- **Fix:** the patch tooling treated CRLF checkouts as local edits and crashed printing its report on a
  Windows console — the 3 long-standing Windows test failures.
- **Fix:** the npm scan never ran on Windows and counted that as a pass. A scan that cannot run is now
  "not run — not a pass", and fails under CI. Audit settings come from the environment over `.env`.
- Accepted dependency risks: `[tool.cradle.audit] accepted_npm` with a reason and a review date.
- Frontend: vitest 5 (critical tinypool advisory), `npm audit fix`; the Tailwind v3 build chain is accepted
  until 2026-12-31. Test matcher types now come from `@testing-library/jest-dom/vitest`.
- **Upgrading:** copy `.gitattributes` and run `git add --renormalize .`; run `make check`. A project's CI
  needs the docker service for the backend suite and sets `FABRIC_STRATEGY` if it is not per-user.

**Deploying on Docker Compose** (`docs/decisions/CRADLE-DECISIONS.md` #50).
- `docker-compose.yml` is now the production stack: Caddy (automatic TLS), frontend, backend, Redis; only
  Caddy publishes ports. PostgreSQL and HippoDb stay outside. README → Deploying has the steps.
- **Fix:** the backend image could not start — it now installs from `uv.lock` and ships `scripts/`, so
  `authz_grant` and `org_import` run inside it. It runs unprivileged.
- **Behaviour change:** outside `APP_ENV=LOCAL`, a per-user backend refuses to start with the placeholder
  or a short `JWT_SECRET`.
- `GET /api/health/ready` checks the database (503 when it does not answer); `APP_DB_POOL_SIZE`.
- CI builds the image. The README's quickstart starts a project from a release tag and lists Docker as a
  prerequisite. Kubernetes is not supported yet.

**Fixes from the pilot's first checkpoint** (a fresh project built from this release).
- **Fix:** `backend/uv.lock` is committed. It was git-ignored while the image runs `uv sync --frozen` on
  it, so the image could not build from a fresh clone or in CI. A test now fails if anything the
  Dockerfile copies is missing or ignored.
- **Fix:** `make test` is green on a new project: the test that parses the live `DEVELOPMENT_PLAN.md`
  skips until the project has one.
- README → "Without make" gives the direct command for every `make` target (CLAUDE.md points to it);
  Python is no longer listed as a prerequisite (uv downloads it), and `install.bat` says so when
  `uv sync` fails. The quickstart says how long the backend suite takes.
- **Upgrading:** delete the `uv.lock` lines from `.gitignore`, then `git add backend/uv.lock`.

**Tenants can be populated** (`docs/decisions/CRADLE-DECISIONS.md` #52; from the pilot's F6).
- **Fix:** tenant isolation was enforced everywhere, but nothing ever gave a principal a tenant, so a
  multi-tenant project could not be built. Migration `0013_tenants.sql` adds `tenants` and
  `tenant_invitations`.
- `make authz-grant EMAIL=… TENANT="…"` makes a tenant's first administrator (creating the tenant if it
  is missing). That administrator invites the rest by email: `authz_invitation:create`/`list`/`revoke`
  at `/api/admin/invitations`.
- **Verifying the email is the application's job** (#53). The project installs
  `tenancy.install_email_verifier((user_id, email) -> bool)`. A verified invitee joins at registration,
  at sign-in, or through `POST /api/me/invitation`. Without a verifier nobody joins. Without an
  invitation a person joins no tenant.
- **New gate:** AGENT.md §10 needs a `**Tenancy:** single | multi` line once filled
  (`make audit-agent-md`). `make audit` Task 11 fails a `multi` project with no verifier installed.
- A tenant is set once: only an empty one, only for a principal holding nothing yet.
- Support staff who need several tenants' data get an account inside each one; there is no
  cross-tenant principal (`AUTHORIZATION.md` §3).
- **Upgrading:** the migrations (`0013`, `0014`) run at startup. Run `make register-functions` so the
  `authz_invitation:*` capabilities are in `registry.json`; existing administrator groups gain them on
  the next `make authz-grant`. Add `**Tenancy:** single` or `multi` to AGENT.md §10. A `multi` project
  installs its email verifier before `make audit` passes.
- **Upgrading:** set a real `JWT_SECRET` before deploying with `APP_ENV` other than LOCAL; replace a
  project's own `docker-compose.yml` only after comparing it with this one.

**Scheduled work** (`docs/decisions/CRADLE-DECISIONS.md` #55; from the pilot's F9).
- A schedule wakes an agent seat at a time or on a recurrence (RFC 5545 rule, IANA time zone) with an
  instruction. `org_schedule:create`/`list`/`update`/`delete` at `/api/org/agents/{seat_id}/schedules`:
  every agent manages its own schedules with nothing delegated; people manage those of the agent seats
  they manage, through their groups. Each schedule shows its next three runs.
- Guards: own seat only, `SCHEDULE_MIN_INTERVAL_MINUTES` (15), `SCHEDULE_MAX_PER_SEAT` (25),
  `SCHEDULE_DEFAULT_TIMEZONE` (UTC); deleting keeps the row, marked deleted.
- Firing: a job on the job runner wakes each due schedule's agent seat once, even with several
  backends (`FOR UPDATE SKIP LOCKED`), through the seat runtime with case `org_schedule:<id>` — a run
  still going blocks the next occurrence; missed runs fire once; a one-off is spent after it fires.
  The reference seat handler gives the agent the instruction; it acts with the seat's authority at
  that moment, and each external or irreversible call is its own inbox item.
- **Agents schedule their own work in chat** (#56): platform tools `schedule_my_work`,
  `list_my_schedules`, `change_my_schedule`, `delete_my_schedule`, always on, the seat always the
  agent's own. `AGENT_SCHEDULING=false` takes them (and the inherited capabilities) from every agent; a
  manager can still delegate them to one. `CustomTool` gains `parameters` and `arguments`; the reference
  runtime now honours `CustomTool.always_on`.
- Frontend building block `lib/schedules.ts` (`useSchedules`, `useCreateSchedule`, `useUpdateSchedule`,
  `useDeleteSchedule`) and types `Schedule`, `ScheduleInput`, `ScheduleChanges`. Docs:
  `EVENT-DRIVEN-WORK.md` §12 "Scheduled work" (including what stays application scope: one approval
  for a whole run, a schedule kind in a project's setup assistant).
- AGENT.md template: the agent-seat table gains "On a schedule"; §10 → Change policy asks who may schedule.
- **Upgrading:** migration `0015_schedules.sql` runs at startup; run `make register-functions`; give
  people's groups `org_schedule:*` where they should schedule for their agents (`make authz-grant` gives the
  first administrator them with `org_*`).

**Reactions are agents' work** (`docs/decisions/CRADLE-DECISIONS.md` #60; the pilot's F20, closed by design).
- Notifications and other reactions to business events belong to agent seats — subscription,
  `external` capability, a pile of what is still waiting, schedules — not to a notification module,
  plain-code subscriber, outbox worker or project job. `EVENT-DRIVEN-WORK.md` §13; the interview and
  `backend/CLAUDE.md` say so. No code change.
- Where an agent sits (#61): mechanics in code, system agents under whoever runs the system, business
  agents under the business owner — `EVENT-DRIVEN-WORK.md` §13. Cradle ships none of them.
- **Agent seats record their layer** (#62, the pilot's F21): `layer` `business` | `system` on agent
  seats — set at creation (`POST /api/org/agents`, org template `"layer"`), changed with
  `PUT /api/org/agents/{seat_id}/layer` (`org_agent:set_layer`), returned by the chart, agent-seat
  reads and process map; `AgentLayer` in `types/org.ts`. A label only. Migration
  `0016_agent_layer.sql`; run `make register-functions`; the AGENT.md template's agent-seat table gains
  a Layer column.
- **Limits reserve; outside capabilities hold no transaction** (#63, the pilot's F22): budgets and
  conditions are checked and counted in a short transaction before the capability runs, and given
  back if it raises. `@requires(..., outside=True)` — implied by `risk="external"` — runs the
  capability with no unit of work and journals it afterwards; `make audit` Task 9g fails one that is
  `@transactional`. **Upgrade:** run `make register-functions` (the registry gains `outside`); drop
  `@transactional` from every external or outside capability and put its reads and writes in short
  `@transactional` helpers; mark model-calling capabilities `outside=True`. `Declaration.outside` in
  `types/authz.ts`.
- **Cradle's test names are reserved** (#64, the pilot's F23): everything Cradle's tests declare in
  a global registry — capabilities, piles, facts, case records — is prefixed `example_`, so a
  project's `invoice:read` or `employee:get` no longer collides with a fixture at import.
  `tests/test_test_names_are_reserved.py` guards it. Test-only; projects never use the prefix.
- **Every agent call counts** (#65, the pilot's F25): the gate adds 1 to a built-in ledger metric
  `calls` for every capability call an agent seat makes, so `calls` budgets ("200 a day, warn at
  80%") and `day.calls` conditions need no declaration. Refused calls and calls sent to a person
  are not counted; a call that raises is given back. **Upgrade:** remove any `ledger={"calls": …}`
  you declared — `calls` is now reserved and fails at import. INBOX.md §8 no longer claims model
  tokens are counted; they are not yet.
- **Project org templates** (the pilot's F26): the template test no longer requires the folder to
  hold only Cradle's ten — a project's own templates are validated alongside them.
- **An agent seat's job description can change** (#66, the pilot's F27): `POST /api/org/agents`
  takes `description`; `PUT /api/org/agents/{seat_id}/description` (`org_agent:set_description`,
  audited) changes it for whoever manages the seat; the setup assistant gains a `describe`
  proposal; agent-seat reads return `description`. Frontend: `AgentSeat.description`,
  `DescriptionChange`, the `describe` proposal in `applyProposals` and `ProposalCard`.
  **Upgrade:** run `make register-functions`, and grant `org_agent:set_description` to the groups
  that manage agent seats (alongside `org_agent:set_layer`).
- **Routes and toolkits are found by folder** (#67, the pilot's F24): startup includes every
  module-level `router` in `agent/routes/` and imports every module in `agent/toolkits/`
  (`agent/discovery.py`); a clash on method and path, or a module that fails to import, stops
  startup. **Upgrade:** take Cradle's `server.py` and `tools.py` as they are — remove your own
  `include_router` lines and toolkit imports — and drop any router that only re-includes another
  route module's router (both would be found: a duplicate).
- **`*` stays everything** (#68, the pilot's F29): `make authz-grant CAPABILITIES="*"` (or
  `resource:*`) keeps a live pattern on the group, matched whenever permissions are computed, so a
  capability added later is held and can be granted on without a re-grant. Migration
  `0017_capability_patterns.sql` (`group_capability_patterns`, view `group_grants`). Admin API: a
  pattern cannot be added there; `DELETE …/capabilities/*` removes it; revoking a key a pattern
  covers is refused. Group list and detail gain `patterns`; each detail capability gains `pattern`
  (`types/authz.ts`). **Upgrade:** re-run each `*` administrator's `make authz-grant` once, so the
  pattern is recorded; tests that truncate tables add `group_capability_patterns`.
- **A case handed to someone else is left alone** (#69, the pilot's F30): a run that ends with an
  open inbox item its seat raised marks the case waiting on a person, and the sweep stops
  re-waking it — no more one confirmation or question per hour for the same case — until the item
  is decided. Agents get `wait_for_outside_reply` (`seat_work:wait`) for waits on someone outside,
  1–720 hours. Migration `0018_work_waiting.sql`; the case view's `working_now` gains `waiting`,
  `waiting_item`, `waiting_until`, `waiting_reason` (`types/process.ts`). **Upgrade:** run
  `make register-functions`; nothing to grant — every agent holds `seat_work:wait`. Pile queries
  need no change.
- **Fix:** `test_cradles_own_frontend_conforms` no longer fails a project whose screens opt out of a
  conformance rule with a reason (`conformance-ignore`), which the audit counts as conforming; it
  checks for failures only (the pilot's F31).
- **Setup by conversation stops offering what was already accepted** (#70, the pilot's F33): the
  conversation request takes `pending`, the proposals the person accepted but has not applied;
  the assistant gets them in `SetupContext.pending` and a repeat comes back with no card.
  `useConverse` takes `{ turns, pending }` as well as the turns alone. **Upgrade:** a screen
  sends its accepted cards with each turn; a project's own assistant reads `context.pending`.
- **Fix:** the audit's F11 rule no longer flags registering the case page
  (`<Route path="/process/cases/:caseRef">`); a project's opt-out for it can go (the pilot's F32).
- **Fix:** every project made from Cradle shared the Docker stack names `cradle-agent-dev` and
  `cradle-agent` and the dev containers' fixed names, so bringing one project's stack up recreated
  another's containers (the pilot's F34). `make init` now names each stack after the agent
  (`garage-desk-dev`, `garage-desk`) and no container has a fixed name. **Upgrade:** set `name:`
  in both compose files to your own and delete each `container_name:` line. A renamed stack gets
  new, empty volumes; the old ones stay under the old name until you remove them.
- **An agent's day starts when the organization's does** (#71, the pilot's CP6 observation): daily,
  weekly and monthly budgets count in `BUSINESS_TIMEZONE` (an IANA name, UTC unless set), not
  always in UTC, and `SCHEDULE_DEFAULT_TIMEZONE` defaults to it. An unknown name stops startup.
  One zone for the deployment. **Upgrade:** nothing, unless your organization is not on UTC — set
  `BUSINESS_TIMEZONE`; the current period's totals may restart or run on once at the switch.
- **Agents know what day it is** (#72): every turn tells the model the organization's date,
  time and zone (`prompts.NOW`, filled per turn by `run_turn`), and that a time without a zone
  is that zone's. New `agent/business_time.py` is the organization's clock — ask it for
  "today". **Upgrade:** a replacement handler adds `NOW` to its prompt and runs turns through
  `run_turn`; a project's own "today" (`date.today()`, `current_date`) moves to
  `business_time.today()`.
- **Fix:** a failed agent call after midnight was given back to the new day, which started
  below zero; it now goes back to the day, week and month it was counted in (#73).
- **Times read the same everywhere** (#74): a schedule rule's `UNTIL=…Z` is accepted (it was
  refused); a schedule's view adds `next_runs_local` (`types/org.ts`); a pile's "since" may be
  a date or a time without a zone, which now means the organization's time, not UTC, and a
  pile that fails is skipped without stopping the sweep; stuck items name their zone;
  `SCHEDULE_DEFAULT_TIMEZONE` is checked at startup. **Upgrade:** a pile that returned naive
  UTC times returns aware ones.
- **Cradle's own plans moved to `docs/plans/cradle/`** (#75), so a project's
  `docs/plans/phase-N.md` never collides with them. **Upgrade:** delete any Cradle plan you
  copied into `docs/plans/`.

**Cradle's decisions in their own file** (`docs/decisions/CRADLE-DECISIONS.md` #59; from the pilot's F17).
- `docs/decisions/CRADLE-DECISIONS.md` holds Cradle's decisions (numbers unchanged, cited
  `CRADLE-DECISIONS.md #N`); `docs/decisions/DECISIONS.md` is the project's alone, from #1. A Cradle
  upgrade replaces the Cradle file and never touches the project's, so their numbers never collide.
  `make audit-decisions` checks both; `fix_decisions.py --cradle` repairs Cradle's.
- **Upgrading:** copy `docs/decisions/CRADLE-DECISIONS.md` in (`UPGRADING-CRADLE.md` Step 1). Leave
  the project's `DECISIONS.md` and its numbers alone — Cradle's old rows (#2–#56) in it may stay as
  history or be deleted; never renumber the project's own rows.

**From the pilot's third checkpoint** (`docs/decisions/CRADLE-DECISIONS.md` #58; F14–F16).
- **Fix:** a project's migrations go in `backend/agent/migrations/project/` (from `0001`, recorded as
  `project:NNNN`, applied after Cradle's), so a Cradle upgrade never collides with a project's numbers.
- **Fix:** `make test` is green on a project with a locked BRD — the init wizard and tenancy tests read
  the template or fixtures, never the repo's AGENT.md, and a test now fails if any test does.
- **Fix:** four more Cradle tests asserted the template's empty state and failed as soon as a project
  added its own tool, capability or migration (the pilot's F18): the tool catalog, `authz-grant` with
  `*`, the shipped-migrations test and the project-migrations folder test now hold for any project.
- **Fix:** the seed tests no longer assert the template's empty seed (`BRIDGES`, `INTENTS`, `RULES`,
  `WORKFLOWS`, `ANCHORS == []`, the pilot's F19); they check each list is well-formed, so filling
  `agent/seed/` as CLAUDE.md asks keeps `make test` green.
- **Upgrading:** move any migration the project added to `agent/migrations/` into `project/`, renumbered
  from `0001`, and record it as applied: `UPDATE schema_migrations SET version = 'project:0001' WHERE
  version = '<old number>'` (once per file) before the next start.

**From the pilot's second checkpoint** (`docs/decisions/CRADLE-DECISIONS.md` #57; F10–F13).
- **Business data and memory, both halves:** the project's tables are the primary source of business
  records; an agent may also remember business data where it helps it, per agent, recorded in AGENT.md
  §6 (new line in the template). `AUTHORIZATION.md` §11 keeps the caveat as guidance — what is
  remembered is not filtered or revoked — and `CLAUDE.md` no longer says "almost always store it in
  HippoDb".
- AGENT.md §1 is the product's identity; each agent's identity is its seat. The interview proposes a
  personal assistant for each kind of person who chats (a person's own chat cannot act); §3 asks who gets one.
- **Fix:** `AGENT_NAME` is slugged where it forms fabric names ("Garage Desk" → `local_garage_desk_…`).
- **Upgrading:** a project whose `AGENT_NAME` has characters other than letters, digits, `-` and `_`
  gets new fabric names; set `FABRIC_NAME` to the old prefix to keep the old fabrics. Add the §6
  "Business data in memory" line and, if useful, the §3 personal-assistants note to AGENT.md.

**Capabilities that always ask a person** (`docs/decisions/CRADLE-DECISIONS.md` #54; from the pilot's F8).
- `@requires(..., risk="external", preauthorizable=False)`: no manager can pre-authorize it for an
  agent, the setup assistant never offers it, and the gate ignores an earlier pre-authorization.
- **Upgrading:** run `make register-functions` — every `registry.json` entry gains `preauthorizable`.

### Upgrading from v2.0.0

Copy the files `UPGRADING-CRADLE.md` Step 1 lists, then reconcile with Claude
Code. The steps that need doing, in order:

1. **Files.** Copy `.gitattributes` and run `git add --renormalize .`; copy
   `docs/decisions/CRADLE-DECISIONS.md` in (leave the project's `DECISIONS.md`
   and its numbers alone); delete any Cradle plan copied into `docs/plans/`;
   delete the `uv.lock` lines from `.gitignore` and `git add backend/uv.lock`.
2. **Migrations.** Move any migration the project added to `agent/migrations/`
   into `agent/migrations/project/`, renumbered from `0001`, and record it as
   `project:NNNN` in `schema_migrations` before the next start. Cradle's
   `0013`–`0018` then run at startup.
3. **Code the project took from Cradle.** Take `server.py` and `tools.py` as they
   are and drop your own `include_router` lines and toolkit imports (#67). Drop
   `@transactional` from external and outside capabilities (#63). Remove any
   declared `calls` ledger metric (#65). A replacement chat or seat handler adds
   `prompts.NOW` and runs turns through `run_turn` (#72); a project's own
   "today" moves to `business_time.today()`. Piles return aware times (#74).
4. **Capabilities.** Run `make register-functions` and commit `registry.json`.
   Re-run each administrator's `make authz-grant` (with `CAPABILITIES="*"` it
   now records a live pattern). Grant `org_agent:chat`, `org_schedule:*`,
   `org_agent:set_layer` and `org_agent:set_description` to the groups that
   manage agents.
5. **AGENT.md.** Run `make audit-agent-md` and add each subsection it names with
   a 🔴 status line, plus `**Tenancy:** single | multi` in §10 (a locked project
   stops and asks first). A `multi` project installs its email verifier.
6. **Settings.** Set `BUSINESS_TIMEZONE` if the organization is not on UTC (the
   current period's budget totals may restart once). Set a real `JWT_SECRET`
   before deploying outside `APP_ENV=LOCAL`. In both compose files set `name:`
   to the project's own and delete each `container_name:` line; a renamed stack
   gets new, empty volumes.
7. **Check.** Run `make check`.

## [2.0.0] - 2026-10-06

A **major** release. SQLite is retired for PostgreSQL, every capability now goes
through the authorization framework, and agents become virtual employees holding
seats on an organization chart. Upgrade through `docs/guides/UPGRADING-CRADLE.md`,
not the patch script; the upgrade, in order, is below.

**`hq_report.py` 1.9.2** (synced from luthen-hq). The whole payload is measured
against HQ's 8 MB cap instead of the snapshot alone against 2 MB, and a 413 is
re-sent once without the BRD snapshot; a large `AGENT.md` no longer makes every
`make hq-sync` fail.

**Virtual employees frontend — backend gaps** (`docs/decisions/CRADLE-DECISIONS.md` #35).
- The 409 for a person holding several seats with none chosen now carries
  `"code": "seat_required"`; match on it rather than on the sentence.
- `GET /api/org/agents/{id}` adds `subscribable` (event keys the seat could
  subscribe to now) and `piles` (declared piles with their descriptions).
- Migration `0012` dates reporting lines in `position_reporting`, written by a
  trigger on every `reports_to` change. A test suite that truncates tables must
  list `position_reporting` along with `positions`.
- A chart manager who appoints people needs `authz_principal:list` on their
  seat's group to search for them.
- **Behaviour change:** `GET /api/inbox/{id}` now returns `raised_by_seat` as the
  seat's title, as the list always did (it was the seat's id); both now also carry
  `raised_by_seat_id`. `GET /api/inbox?state=all` lists items in every state.

**Frontend building blocks — requests, refusals, access writes** (both the authorization and the virtual employee screens).
- `apiRequest` is exported from `lib/api.ts`: the one request function, so every
  failure is an `ApiError`. `frontend/CLAUDE.md`'s data-fetching example used raw
  `fetch` and a generic `Error`, which lost the server's reason; it is corrected.
- `<Refusal error={...} />` shows any failure: the server's words for 403/409/422,
  the missing capability for a plain "not permitted", only "Not found." for 404.
  Projects stop writing their own (authz workflow Step 4).
- `useAccessMutation` refreshes entitlements after every write that can change access.

**From the acceptance build** — a fresh agent built an inbox and an admin screen from the
guides alone, then broke each rule in turn; the audit caught every one.
- New building blocks: `useHeldCapabilities()` (show what the caller holds without
  breaking F4), `useActingSeatId()`, `<AgentIcon>`.
- Task 10 no longer flags a project's own words: `{patient.condition}`,
  `/legal/cases/…`, `/api/chat/messages`, `{order.detail}`, `toast.message`. It now
  also catches `{error.message}` (which shows "403 …"), `` fetch(`${base}/api…`) ``,
  `switch (err.detail)`, `err.detail.toLowerCase().includes(…)` and
  `` navigate(`/process/cases/…`) ``. What it still cannot see is listed in
  `FRONTEND-CONFORMANCE.md` §5.

**Fixes from validating the frontend guidance** (`docs/decisions/CRADLE-DECISIONS.md` #39).
- Chart positions carry `vacant` and `items_go_to`; inbox items carry
  `addressed_to` / `addressed_to_id`; the agent seat page carries
  `event_descriptions`; the principal directory finds positions by title and group
  members carry `title`.
- **Audit:** restriction create/lift and group delete now keep what was granted or
  hidden, so access can be reconstructed after the rows are gone.
- `make authz-grant` warns when the person holds a seat.
- Frontend: `usePinnedProposal`, `<ProposalCard>`, `CaseRef linked`; `Member.kind`
  includes `"position"`, `Entitlements` has `seat_id`; the type `CaseRef` in
  `types/process.ts` is renamed `CaseReference` (it clashed with the component).
- **`make audit` Task 10:** F9 no longer flags map edges' `"limit"` or inbox items'
  `"budget"`; F4 always runs; F5–F7 run for either UI and check every guarded route.
  **Upgrading:** an authorization-only project now also needs `SeatGate` around its
  guarded routes (F7).

**Virtual employee screens — the guide, workflow and reference prototype** (`docs/decisions/CRADLE-DECISIONS.md` #38).
- `docs/guides/VIRTUAL-EMPLOYEES-FRONTEND.md` and `frontend/.claude/workflows/06-virtual-employees.md`:
  how a project builds its seats, chart, agent seat, setup-by-conversation, inbox,
  spend and process screens from its BRD.
- `docs/guides/FRONTEND-CONFORMANCE.md`: the rules F1–F11 and checklist C1–C15 for
  both the authorization and the virtual employee screens; `03-pr-prep.md` asks for
  the ticked checklist.
- `AUTHZ-FRONTEND.md` corrected where phase 1 made it stale: risk classes are
  enforced for agents, and agent seats get capabilities by delegation.

**`make audit` Task 10 — frontend conformance** (`docs/decisions/CRADLE-DECISIONS.md` #37).
- A project's own screens must use the shared building blocks: rules F1–F3 always
  (no raw `fetch` to `/api`, no branching on error wording, errors only through
  `<Refusal>`), F4–F6 for authorization screens, F5 and F7–F11 for virtual employee
  screens. Each failure names the rule, the file and line, and the guide paragraph.
- Opt out of one line with `// conformance-ignore F<n>: <reason>`; every opt-out is
  printed on each run. Guarded route prefixes are set in `frontend/conformance.json`.
- **Upgrading an existing project:** run `make audit`. Screens written before the
  building blocks will fail F1/F3 at least — move their requests to `apiRequest`
  and their errors to `<Refusal>`.

**Frontend building blocks — virtual employee screens.**
- `lib/inbox.ts`: `useInbox` (polled), `useDecideItem` — approve and correct do not
  type-check without the version on screen — and `useSendMessage`, which always
  sends `version_seen`. Both refresh the inbox even after a 409.
- `lib/setup.ts`: `useSetupAssistant`, `useConverse`, and `applyProposals`, which
  applies confirmed setup proposals through the seat's own endpoints in a safe
  order, stopping at the first refusal and reporting what applied.
- `<RuleText>` shows a limit or filter as its approved sentence, the expression
  behind a disclosure; `<CaseRef>` links a case and shows a hidden record's
  `<resource>:(not visible to you)` as is, never as a link.

**Virtual employees frontend — set up agent seats by conversation** (`docs/decisions/CRADLE-DECISIONS.md` #36).
- New seam `agent/setup_assistant.py`: install the project's model with
  `setup_assistant.install(...)`. `POST /api/org/agents/{id}/conversation`
  (`org_agent:converse`, read) returns the assistant's reply with at most one
  proposal, checked against what the seat could be given; nothing is applied.
  `GET /api/org/setup-assistant` says whether one is installed; without one the
  conversation endpoint answers 409 `code: "assistant_not_installed"`.
- New capability `org_agent:converse`: re-run `make authz-grant` for an existing
  administrator to receive it.
- `Conflict` takes an optional `code`, sent in the 409 body when set.
- Frontend types `SetupTurn`, `SetupProposal`, `SetupReply` in `types/org.ts`.

**Virtual employees frontend — the thin shared layer** (`frontend/CLAUDE.md`, "Seats").
- `SeatGate` wraps the signed-in routes: a person holding several seats chooses one
  before the page, instead of meeting a 409. `lib/seats.ts` has `useSeats`,
  `useChooseSeat` and `isSeatRequired`; `ApiError` gains `code`; the auth store
  gains `setToken`.
- Response types for every phase-1 endpoint: `types/org.ts`, `types/inbox.ts`,
  `types/process.ts`. The template still ships no screens for them.

**Virtual employees, phase 1 — hardening** (`docs/decisions/CRADLE-DECISIONS.md` #34).
- **Audit retention.** `AUDIT_RETENTION_DAYS` turns on a job that deletes audit
  records older than the period, in batches (`agent/events/retention.py`). Default
  `0` keeps everything: set it from your `AGENT.md` §10. Migration `0011` adds the
  index it needs.
- **Behaviour change:** `make authz-grant` now also grants the first administrator
  `inbox:list`, `inbox:read`, `inbox:decide` and `inbox:message`. Without them no
  person could ever be given the inbox. Re-run it for an existing administrator to
  add them; it is idempotent.
- **Fix:** replicas starting together on an empty database no longer race on
  creating the app tables (one of them failed to start).
- **Fix:** `make audit` Task 3 no longer treats a reference example in a docstring
  or comment as a multi-conversation chat.

**The process map, case view and bottleneck view, as data**
(`docs/reference/EVENT-DRIVEN-WORK.md` §9). `GET /api/process/map`,
`/api/process/cases/{case}` and `/api/process/bottlenecks`, each a new `read`
capability (`org_process:*`) covering the caller's part of the chart. Projects with
row-filtered resources declare `@case_record` loaders (`agent/authz/records.py`) so
filtered people can see their own cases; without one they are refused. Inbox items
from an agent's refused call now carry its case automatically
(`@requires(entity=...)`). No migration. The screens come with the frontend phase.

**Event-driven work, part 3: piles, sweeps and stuck states**
(`docs/reference/EVENT-DRIVEN-WORK.md` §7–§8). Projects declare the records waiting for
a seat with `@pile`; a subscription names its pile and may set `stuck_after_hours`. A
`sweeps` job re-wakes seats from their piles, so a lost event is a delay, and raises a
`stuck` inbox item when a case waits too long. Migration `0010`; settings
`SEAT_SWEEP_BACKOFF_MINUTES`, `SEAT_SWEEP_BATCH`. **Behaviour change:** an event body
over 64 KB is published as a marker, not the data — read the record by its id.

**Event-driven work, part 2: subscriptions and the seat runtime**
(`docs/reference/EVENT-DRIVEN-WORK.md` §3, §5, §6). Managers subscribe agent seats to
business events, optionally filtered (`/api/org/agents/{id}/subscriptions`,
`org_agent:subscribe` / `unsubscribe`); the runtime (`agent/seats/`) routes each event
through the delivery gate per seat and runs the project's `SeatHandler` on worker
threads, one claim per seat and case. Migration `0009`; settings `SEAT_WORKERS`,
`SEAT_QUEUE_SIZE`, `SEAT_CLAIM_LEASE_MINUTES`, `SEAT_SUBSCRIPTION_REFRESH_SECONDS`.

**Event-driven work, part 1: the case journal and who may hear an event**
(`CRADLE-DECISIONS.md` #32, `docs/reference/EVENT-DRIVEN-WORK.md`). Every successful non-read
call of a capability that declares its `entity` now writes a `case_journal` entry in
the same transaction (migration `0008`); `@requires(..., related={...})` adds the
other cases it touched. **Behaviour change:** a subscriber now also hears an event
when it holds any read-class capability on the event's resource — for successes
only. Capabilities declaring an entity now run inside a unit of work in per-user mode.

**The inbox, part 4: budgets and facts** (`docs/reference/INBOX.md` §3, §8). Per-agent-seat
budgets on any ledger metric (`PUT /api/org/agents/{id}/budgets/{metric}/{period}`,
`org_agent:set_budget`): a warning item at the threshold, and at the cap the agent's
calls stop with `BudgetExhausted` until the owner raises it. `ledger` accepts a
constant to count calls. Spend rolls up at `GET /api/org/spend` (`org_agent:read_spend`).
Conditions can read project-declared facts (`@fact`, `facts.<name>`). Migration
`0007_budgets`; a second job, `budget_warnings`. Re-run `make authz-grant` for the
new capabilities.

**The inbox, part 3: deadlines, escalation and vacancies** (`docs/reference/INBOX.md`
§6–§7). A job runner (`agent/jobs.py`, `JOBS_INTERVAL_SECONDS`, default 60) moves
undecided items up the chart; `PUT /api/org/agents/{id}/deadline`
(`org_agent:set_deadline`) sets an agent seat's item deadline. A vacant seat's items
show to the next occupied seat up, and a seat falling vacant with agents beneath it
is announced there once. Migration `0006_inbox_overdue`.

**The inbox, part 2: conversations and approval by message** (`docs/reference/INBOX.md`
§5). `POST /api/inbox/{id}/messages` (`inbox:message`); with an approval classifier
installed (`agent/approval_classifier.py` — an LLM, which the template does not wire),
"ok, pay it" approves exactly the proposal version the person saw. Agents gain
`reply_to_owner` and `read_my_item` tools and the always-held `inbox:follow`.

**The inbox, part 1: items and the risk gate** (`CRADLE-DECISIONS.md` #31,
`docs/reference/INBOX.md`). An agent calling an irreversible, unclassified or
not-pre-authorized external capability, or going beyond its limits, now opens an
item in its owner's inbox holding the exact call; the tool result is
`sent_to_owner` with the item id. People list, read and decide items at
`/api/inbox` — approve, correct, reject, take over — and an approval runs as the
person, with their own permissions. Every agent gets an `ask_owner` tool.
Migration `0005_inbox`; capabilities `inbox:list`, `inbox:read`, `inbox:decide`
(grant them to the seats that supervise agents), `inbox:ask`, `inbox:reply`,
`org_agent:preauthorize`. **Behaviour change:** agents' unclassified capabilities
now ask first — declare `risk=` on every capability an agent should use alone.

**Agent limits and the seat ledger** (`CRADLE-DECISIONS.md` #30, `docs/reference/VIRTUAL-EMPLOYEES.md`
§4). A manager attaches a condition to a delegated capability — `args.total <= 25000
&& week.prepared_total + args.total <= 50000` — and `@requires` refuses an agent's
call beyond it with `BeyondLimits`. A capability declares the running totals it adds
to with `@requires(..., ledger={...})`. New dependency `cel-expr-python==0.1.3`;
migration `0004_limits_and_ledger`; capability `org_agent:set_condition` (re-run
`make authz-grant`). `transactions.unit_of_work()` is now public.

**Organization chart templates** (`CRADLE-DECISIONS.md` #29, `docs/reference/VIRTUAL-EMPLOYEES.md`
§1). Ready-made charts per business domain in `backend/agent/org_templates/`, imported
whole or by branch through `/api/org/templates` under three `org_template:*`
capabilities. Ten domains: adult care, catering and events, accounting firm,
hospital, airport ground operations, warehouse and distribution, retail chain, hotel,
manufacturing plant and property management. Migration `0003_position_descriptions` adds
`positions.description` and `template_ref`; the chart now returns both. Existing
administrators re-run `make authz-grant` for the new capabilities.

**Agent seats and delegation** (`CRADLE-DECISIONS.md` #28, `docs/reference/VIRTUAL-EMPLOYEES.md`
§4). A person creates an agent seat beneath their own and delegates capabilities to
it from what their seat holds; the agent's authority is resolved live as
`effective(seat above) ∩ delegated`. New: `/api/org/agents/*` under eight
`org_agent:*` capabilities, and `agent/toolkits/adapter.py`, through which an
agent's tool calls run. Migration `0002_agent_seats` runs on first start. A person
holding no seat owns their Buddy through an implicit seat with their own groups,
so a project without a chart behaves as before. Existing administrators re-run
`make authz-grant` for the `org_agent:*` capabilities; `authz-grant` now applies
migrations first.

**The organization chart** (`CRADLE-DECISIONS.md` #27, `docs/reference/VIRTUAL-EMPLOYEES.md`
§2). Positions are principals; people hold them and act in one at a time, on the
seat's authority alone. New: `/api/org/chart`, `/api/org/positions`,
`/api/org/positions/{id}/holders/{holder_id}`, `GET /api/me/seats`,
`POST /api/me/seat`, under seven new `org_*` capabilities; `/api/me/entitlements`
gains `seat_id`. Migration `0001_positions` runs on first start. A project that
models no chart is unchanged. Existing administrators re-run `make authz-grant`
to receive the `org_*` capabilities. `CLAUDE.md`'s "No agent-network module"
lock is replaced by the virtual employee model (`CRADLE-DECISIONS.md` #17).

**Schema migrations** (`CRADLE-DECISIONS.md` #26). Changes to existing tables now ship as
numbered SQL files in `backend/agent/migrations/`, applied once each at startup by
`agent/migrate.py` and recorded in a new `schema_migrations` table. Nothing to do for
an existing project: the table is created on first start and there are no migrations
yet. If your project changed a baseline `CREATE TABLE` by hand to alter an existing
table, that change never reached databases that already had the table — move it into
a migration. Rules: `backend/agent/migrations/README.md`.

**Principal directory for authorization administration** (`CRADLE-DECISIONS.md` #10).
`GET /api/admin/principals` (email-prefix search) and
`GET /api/admin/principals/{id}` (groups and principal-scope restrictions), under
the new capabilities `authz_principal:list` and `authz_principal:read`; group
members in `GET /api/admin/groups/{id}` now include `email`. See
`docs/reference/AUTHORIZATION.md` §6a.

**Tool catalog and event detail** (`CRADLE-DECISIONS.md` #12). `GET /api/admin/tools`
(`authz_tool:list`) lists the agent's tools — the SDK's memory tools and
`discover_more_tools`, and the project's own. `GET /api/admin/events/{key}`
(`authz_event:read`) returns one event type with its source and who may
subscribe. From the SDK a Cradle agent now takes only the memory tools: if your
project registers `os_*` or `calc_*` tools, remove them (`CLAUDE.md` → Tool
loading).

**`make authz-grant CAPABILITIES=…`** (`CRADLE-DECISIONS.md` #15): give the first
administrator the project's own capabilities (`employee:*`, `payroll:read`, `*`) in
the same group, so they can build domain groups in the admin UI. All or nothing; a
typo grants nothing.

**Guidance for building authorization screens.** `docs/guides/AUTHZ-FRONTEND.md`
(rules, screens, BRD → screens), a clickable reference prototype in
`docs/guides/authz-frontend/`, the playbook `frontend/.claude/workflows/05-authz-admin.md`,
and every `/api/admin/*` response shape typed in `frontend/src/types/authz.ts`. The
template still ships no admin UI.

**Audit Task 9f** (`CRADLE-DECISIONS.md` #14): every tool in `agent/tools.py` or
`agent/toolkits/` must reach a `@requires` function, except memory tools listed in
`[tool.cradle.authz] memory_tools`. A project with a tool whose handler is a plain
function will now fail `make audit` until the tool is backed by a capability.

**Buddy delegation decided** (`CRADLE-DECISIONS.md` #13): a Buddy will hold the
capabilities its owner delegates, not all of the owner's. Nothing changes until
agent principals are built.

**Capability detail** (`CRADLE-DECISIONS.md` #11). `GET /api/admin/capabilities/{key}`,
under the new capability `authz_capability:read`, returns one capability in full:
its declaration, events, the groups granting it and its sibling capabilities.
`registry.json` entries gain `entity`, `entity_from_result` and `audit_fields`, and
descriptions are now the docstring's whole first paragraph — run
`make register-functions` after upgrading and commit the regenerated file.

**Frontend authorization layer** — the project-agnostic pieces of an
authorization UI, not a UI: `ApiError` (failed requests keep `status` and the
server's `detail`; `message` is unchanged, so existing callers keep working),
`useEntitlements()` / `useCan()` and the `RequireCapability` route guard. Usage
rules in `frontend/CLAUDE.md` → "Authorization".

**Action required when upgrading a per-user project:** re-run
`make authz-grant EMAIL=...` for each existing administrator — it grants every
live `authz_*` capability, so this adds the five new ones.

**Authorization framework, PostgreSQL app database and SSE-only transport** — cut as
"v1.10.0" in `6e4f378` but never released under that number, which went to the
`hq_report` release below.

**Authorization framework, phase 1 (human principals).** Full design and what
ships: `docs/reference/AUTHORIZATION.md`; decisions `docs/decisions/CRADLE-DECISIONS.md`
#4–#8.

**Action required when upgrading a per-user project:**
- Appoint the first administrator: `make authz-grant EMAIL=you@example.com`.
  Nobody holds the admin capabilities until then, by design.
- The app's database user must be able to create tables, functions and
  triggers — the schema, including the cache-invalidation triggers, is applied
  at startup. **PostgreSQL 15+** is required.
- Each backend process holds **one extra database connection** (the permission
  cache's `LISTEN`). Count it against `max_connections`.
- Behind **PgBouncer in transaction-pooling mode**, `LISTEN` does not work:
  point `APP_DB_URL` at PostgreSQL directly, or set `AUTHZ_CACHE_SIZE=0`.
- Tokens issued before the upgrade get 401 from the new endpoints until the
  user signs in again, which creates their principal row.
- `EVENT_BUS=redis` needs `REDIS_URL`, and Redis then holds real data (event
  bodies): secure it like a database and set `maxmemory`. The default
  `EVENT_BUS=memory` needs nothing, but is single-process only.

**What ships:**
- Capabilities: `@requires("<resource>:<action>", risk=...)` on service
  functions and tools, principal first; `make register-functions` generates
  `agent/authz/registry.json`, reconciled into the database at startup
  (retire, never delete).
- Groups as the only grant path; column and row restrictions composed
  least-restrictively across groups and tightened per principal; tenancy.
- `get_principal` — the one place a request becomes a principal; 401 / 403 / 404
  kept distinct. `GET /api/me/entitlements`.
- Permissions cached per process, invalidated by database triggers through
  `LISTEN/NOTIFY` (`AUTHZ_CACHE_SIZE`).
- Every capability call publishes an event with the caller's result;
  subscribers receive it only as their own current permissions allow. Audit is
  one subscriber: append-only `audit_log` with an allow-list transformer.
  `EVENT_BUS=memory|redis`, `AUDIT_SINK=postgres|none`.
- `@transactional` — commits, rolls back, and releases events only after commit.
- Administration over HTTP (`/api/admin/*`): groups, grants, members,
  restrictions — refused, with the reason, whenever it would reach beyond the
  administrator's own access.
- `make audit` Task 9: five build gates holding the conventions in place.
- `docker-compose.dev.yml` adds Redis. Redis is also a test dependency, via
  testcontainers.
- `docs/guides/BRD-AUTHORIZATION-QUESTIONS.md` and `CLAUDE.md` → "From BRD to
  authorization": how a client's BRD becomes groups, restrictions and risk classes.

**Fixed along the way:** `make register-functions` run from the repo root.

**Not in this phase:** agent principals and the tool adapter, risk-class
enforcement for agents, special agents, a subscription API, audit retention —
see `AUTHORIZATION.md` §10.

**PostgreSQL app database and SSE-only transport** — developed alongside v1.9.x
but not released with it (v1.9.0 and v1.9.1 are still SQLite); the
authorization framework is built on it:

- App database moved from SQLite to PostgreSQL (psycopg 3 + a connection pool).
  No downstream action required — every project had already migrated itself by
  hand, which is why this ships with no data-migration tooling.
- `APP_DB_URL` now defaults to empty rather than a plausible local URL. Only
  per-user agents open a connection; single-fabric still needs no database.
- Backend tests run against a throwaway `postgres:17-alpine` container via
  testcontainers — **Docker is now a prerequisite for the test suite**, and it
  fails naming Docker rather than skipping those tests.
- `docker-compose.dev.yml` provisions its own PostgreSQL with a healthcheck;
  `docker-compose.yml` deliberately ships none and expects an external database.
- Both compose files declare an explicit project `name:`, so a Cradle stack can
  no longer adopt and recreate an unrelated project's containers.
- SSE is the only chat transport. WebSocket remnants retired, and
  `frontend/nginx.conf`'s `/api/` block fixed — nginx's default 60s
  `proxy_read_timeout` was severing any longer generation.
- The starter now implements the Task 1 hardening mandates it previously only
  documented: `intentionallyAborted`, `flushSync`,
  `LITELLM_LOCAL_MODEL_COST_MAP`.

### Upgrading, step 1 — PostgreSQL, SSE and authorization

Follow `docs/guides/UPGRADING-CRADLE.md`, and see its "Adopting the
authorization framework (v2.0.0)" section. The database and transport half:

Nothing is required for the database — you are almost certainly already on
PostgreSQL. What is worth copying across, roughly in order of value:

1. The explicit `name:` in both compose files, if you run more than one Cradle
   project on the same machine.
2. `frontend/nginx.conf`'s `location /api/` settings, if you deploy behind nginx
   and generations can run longer than a minute.
3. `curl` in `backend/Dockerfile.dev`, if your Docker dev stack's frontend has
   never started.
4. The `intentionallyAborted` and `flushSync` guards, if `make audit` still
   reports Task 1 failures.

---

### Upgrading, step 2 — virtual employees and the frontend rules

After step 1, in order:

1. **Migrations run themselves** on first start (`0001`–`0012`), and
   `make authz-grant` applies them too. A test suite that truncates tables must
   also list `position_reporting` alongside `positions`. A hand edit to a
   baseline `CREATE TABLE` never reached existing databases; move it into a
   migration (`backend/agent/migrations/README.md`).
2. **Re-run `make authz-grant EMAIL=...`** for each existing administrator. It
   is idempotent and adds the new `authz_*`, `org_*`, `org_agent:*`,
   `org_template:*` and `inbox:*` capabilities.
3. **Run `make register-functions`** and commit the regenerated
   `registry.json`; entries gain `entity`, `entity_from_result` and
   `audit_fields`.
4. **Run `make audit`.** Expect Task 9f to flag any tool whose handler is a plain
   function, and Task 10 to flag screens written before the building blocks
   (raw `fetch`, branching on error wording). An authorization-only project also
   needs `SeatGate` around its guarded routes (F7).
5. **Remove `os_*` and `calc_*` tools** if the project registers them.
6. **Declare `risk=` on every capability an agent should use on its own** —
   agents' unclassified capabilities now ask their owner first.
7. **Set `AUDIT_RETENTION_DAYS`** from `AGENT.md` §10.

**Behaviour changes to check against existing code:** a subscriber now also hears
an event when it holds a read-class capability on its resource (successes only);
an event body over 64 KB is published as a marker, so read the record by id;
`GET /api/inbox/{id}` returns `raised_by_seat` as the seat's title (the id is now
`raised_by_seat_id`); a person holding several seats with none chosen gets a 409
with `code: "seat_required"`; `make authz-grant` warns when the person holds a
seat.

**New dependency:** `cel-expr-python==0.1.3`, imported only by
`agent/authz/conditions.py`.

## [1.10.0] - 2026-09-30
- **`hq_report.py` 1.9.1** — sends a structured, per-section-hashed
  **`brd_snapshot`** of `AGENT.md` (client-visible vs internal sections, plus
  branch/commit) so Luthen HQ can keep BRD versions and show a client what each
  Change Request changed; and **`cr_refs`** on every plan task, read from
  `CR-NNN` in the Major Task heading parenthetical or a `[CR-NNN]` sub-task tag.
  Generated at sync time — nothing to maintain by hand. HQ versions the BRD from
  `main` only.
- **Documented habits** — tag plan tasks with their CR; keep a CR's spec edits
  inside its register row's sections (`docs/reference/CLIENT-REQUESTS.md` §6,
  `CLAUDE.md` → "Client requests").

Full notes: `docs/released_versions/v1.10.0.md` at tag `v2.3.1`.

## [1.9.1] - 2026-09-29
- **`hq_report.py` 1.8.0** — reads the decisions log from
  `docs/decisions/DECISIONS.md` first, then an inline `AGENT.md` §13 table;
  reports *unknown* (never an empty list) when neither yields a table, so a
  v1.9.0 project no longer wipes its decisions timeline on Luthen HQ.
  `--update` compares content instead of the version string, writes
  atomically and always exits 1 on failure. `LUTHEN_HQ_URL` defaults to
  `https://hq.luthen.ai`.
- **`make hq-update`** wraps `hq_report.py --update`.
- **`cradle-core-only` markers** in `bitbucket-pipelines.yml` and `Makefile`
  around the release announce step, its variable docs and `cut-patch`, so
  Luthen HQ's provisioning can strip them from new project repos.
- **`announce_to_hq.py` repo-name guard** — skips unless
  `BITBUCKET_REPO_FULL_NAME` is `aldi-workspace/cradle`.
- `backend/.env.example` sets the (non-secret) `LUTHEN_HQ_URL`.

Full notes: `docs/released_versions/v1.9.1.md` at tag `v2.3.1`.

## [1.9.0] - 2026-09-28
- **Client Requests (CR) support** — full in-repo procedure (`CLAUDE.md`),
  register grammar and tag rules now in-repo
  (`docs/reference/CLIENT-REQUESTS.md`), an `AGENT.md` register stub,
  `docs/templates/client-request-template.md`, `docs/client-requests/README.md`,
  `make cr-pull`, and the register parser in `backend/scripts/hq_report.py`.
- **`hq_report.py`** synced from the canonical copy: `_strip_full_bold`
  fixes a decision title showing literal asterisks on Luthen HQ's
  `ProjectTimeline.tsx`.
- **DT-reporting scaffold + Luthen HQ hub integration landed**:
  `make hq-sync` / `hq_report.py`, `announce_to_hq.py` HMAC-signing a
  version announcement to Luthen HQ on merge to `main`, both wired into
  `bitbucket-pipelines.yml`; `LUTHEN_HQ_URL` now points at the real hub,
  `https://hq.luthen.ai`.
- **hippo-ui Docker fix** — dev image was fetching the Electron binary on
  `npm ci` even though the container only runs the Vite dev server, failing
  with `EAI_AGAIN github.com` on networks that can't reach it (e.g. Docker
  Desktop on Windows behind a VPN). Skipped via `ELECTRON_SKIP_BINARY_DOWNLOAD=1`.
- **`docs/` reorganized** into `guides/`, `reference/`, `protocols/` — the 15
  previously-flat files split by kind (how-to, conceptual reference,
  CLAUDE.md's own backing docs); every cross-reference updated to match.
- **`AGENT.md` §13 Decisions log moved to `docs/decisions/DECISIONS.md`** —
  §13 is now a pointer only, so a long-lived project's decisions log no
  longer grows unbounded inside the BRD. `make init`'s wizard writes the
  seed decision there instead of into `AGENT.md` directly.
- **`make audit-agent-md`** (`backend/scripts/audit_agent_md.py`) — checks
  `AGENT.md` has every front-matter key and section
  `docs/templates/agent-md-template.md` defines. CLAUDE.md's session-start
  protocol runs this first and reconciles any gap automatically — built for
  the luthen-analyst → luthen-hq handoff, where an externally-authored
  `AGENT.md` may replace the template's own before a project starts.
- **`docs/guides/UPGRADING-CRADLE.md`** — new guide for catching an existing
  project up to a newer Cradle version via `CHANGELOG.md`,
  `docs/released_versions/`, and Claude Code. Now also covers adopting
  Client Requests into a project that predates this release.
- **Decisions-log merge-collision tooling** — `make audit-decisions` /
  `make fix-decisions` detect and renumber a duplicate `#` in
  `docs/decisions/DECISIONS.md` (two branches independently picking the
  same "next available" number), via each row's git-blame commit date,
  cascading the rename into the Supersedes column and any `Decision N`
  cross-reference.
- **Patch-only upgrade path** — `make cut-patch` generates a single
  self-contained script (`docs/guides/UPGRADING-CRADLE-PATCH.md`) that
  3-way-merges a same-`MAJOR.MINOR` patch release into an already-started
  project with no shared git history required; refuses to generate if the
  diff between the two tags touches anything project-owned.
- **`audit_agent_md.py` content-shape checks** — on top of the existing
  structural check, flags §13 written as an inline decisions table instead
  of a `DECISIONS.md` pointer, §6 never mentioning HippoDb, and §8 missing
  its `### Frontend design` subsection — gated so a still-`🔴 [OPEN]`
  section is never flagged.
- **Reference template bug fixes**: `Settings()` no longer leaks the real
  `backend/.env` into tests; `backend/Dockerfile.dev` now installs `curl`
  so the compose healthcheck works; `seed_load.py`'s `_SdkAdapter` has the
  HippoDb logging every module is required to have; `audit_hardening.py`'s
  eager-title check no longer false-positives on a single-conversation UI;
  shared `Button.tsx` no longer hardcodes `text-white` on a light accent;
  `make init` refuses to silently overwrite an already-`locked` `AGENT.md`
  (needs `--force`), and its default persona no longer says "an HippoDb
  agent"; the reference `Chat.tsx` no longer collides two turns' messages
  onto one hardcoded id.
- **Two more known `hippodb-agent-sdk` issues documented**
  (`docs/protocols/SDK-LINKAGE.md`): `BaseAgent.history`'s unbounded,
  un-scoped, tool-calls-stripped list, and `ToolDiscovery`'s two-phase
  search silently going undiscoverable once a fabric fills with similar
  non-tool content — both with a Cradle-side mitigation. `CLAUDE.md` also
  gets the `index_tools()`-must-be-called-manually instruction, a
  `conversation_log`/`manifest_fn` caveat, a Step 0 content-compare
  mandate, and a BRD-interview check against externally-authored
  non-HippoDb store proposals.
- **`hippodb-agent-sdk` bumped to `1.3.0`** — fixes two of the issues just
  documented: `BaseAgent.history` now genuinely scoped per
  `conversation_id` with a configurable cap, and `ToolDiscovery`'s
  type-filtered search now runs unconditionally instead of only when an
  untyped pass already found a hit. Also delivers the highest-priority ask
  for the still-open silent-fabric-deletion issue (a typed
  `FabricNotFoundError` that now actually propagates) and bounds the
  fabric-seeding hang's specific reported mechanism at a 5s timeout.
  `backend/agent/chat.py`'s reference stub updated to pass
  `conversation_id=user_id` accordingly.

Full notes: `docs/released_versions/v1.9.0.md` at tag `v2.3.1`.

## [1.8.0] - 2026-08-24
- WebSocket chat transport replaced with SSE (`POST /api/chat/stream`); auth
  moves from a JWT query param to the `Authorization` header.
- Memory deduplication guidance added to the default role prompt.
- `dev_tools/hippo-ui/` — standalone HippoDb fabric browser (graph, Think, Query).
- Default `MODEL` bumped to `anthropic/claude-sonnet-5`.

Full notes: `docs/released_versions/v1.8.0.md` at tag `v2.3.1`.

## [1.7.0] - 2026-08-03
- `hippodb-agent-sdk` is now a public PyPI package — no more GCP
  service-account auth to install it. GCP install scaffolding removed.

Full notes: `docs/released_versions/v1.7.0.md` at tag `v2.3.1`.

## [1.6.0] - 2026-08-03
- Shared UI component library — 21 accessible primitives in
  `frontend/src/components/ui/`, all skinned via `--ds-*` tokens.
- Four frontend Claude Code slash commands and four playbook workflows.
- `frontend/CLAUDE.md` instrumentation fixes; dependency + vulnerability patches.

Full notes: `docs/released_versions/v1.6.0.md` at tag `v2.3.1`.

## [1.5.1] - 2026-06-25
- `make audit` Tasks 7–8: `pip-audit` and `npm audit` dependency CVE scanning.
- `docs/cradle-overview.html` — single-page platform reference with a
  live-streaming `make audit` demo.

Full notes: `docs/released_versions/v1.5.1.md` at tag `v2.3.1`.

## [1.5.0] - 2026-06-17
- Dependency CVE scanning wired into `make audit` (Tasks 7–8).
- `docs/cradle-overview.html` platform overview doc added.

Full notes: `docs/released_versions/v1.5.0.md` at tag `v2.3.1`.

## [1.4.0] - 2026-06-12
- Mandatory static analysis gate (ruff → mypy → bandit; tsc → eslint).
- `make audit` Task 5 (API auth coverage) and Task 6 (LLM routing misconfiguration).
- Multi-model LLM routing support; `.env`-only switch from single-model.
- `make init` reliability fixes (`.env` preservation, `FABRIC_STRATEGY`).

Full notes: `docs/released_versions/v1.4.0.md` at tag `v2.3.1`.

## [1.3.2] - 2026-06-08
- Logging extended to `sdk.agent` / `sdk.runner`; `memory_anchor.py` logger
  namespace and unwrapped-call bugs fixed.

Full notes: `docs/released_versions/v1.3.2.md` at tag `v2.3.1`.

## [1.3.1] - 2026-06-05
- Fabric names namespaced by `APP_ENV` + agent name (or explicit
  `FABRIC_NAME`) so DEV/QA deployments sharing a HippoDb server no longer
  bleed memory into each other.

Full notes: `docs/released_versions/v1.3.1.md` at tag `v2.3.1`.

## [1.3.0] - 2026-06-04
- Full frontend design system layer: 9 built-in presets + Bring-Your-Own
  pathway, interactive `preview.html` catalog, BRD-driven interview.
- HippoDb operation logging infrastructure (`docs/protocols/LOGGING.md`).
- Post-implementation hardening workflow, later automated as `make audit`.
- Docker dev stack for Windows-to-Linux parity.
- Python requirement bumped to 3.12+; `CLAUDE.md` split for size; Windows
  install fixes.

Full notes: `docs/released_versions/v1.3.0.md` at tag `v2.3.1`.

## [1.2.1] - 2026-05-26
Initial tagged release. BRD workflow (`AGENT.md` + `CLAUDE.md`), HippoDb-backed
backend agent (fabric, seed system, memory anchoring, JWT/bcrypt auth), React
+ Vite + Tailwind frontend, Docker + Kubernetes deployment scaffolding.

Full notes: `docs/released_versions/v1.2.1.md` at tag `v2.3.1`.
