# VIRTUAL-EMPLOYEES-FRONTEND.md — building a project's virtual employee screens

> **Audience:** a coding agent (or developer) in a Cradle project that runs in
> **per-user mode** and models an organization chart with agent seats. Read
> `frontend/CLAUDE.md` → "Seats" and `docs/guides/FRONTEND-CONFORMANCE.md` first —
> the rules (F1…) and checklist (C1…) every screen keeps are there. The
> step-by-step playbook is `frontend/.claude/workflows/06-virtual-employees.md`.

The template ships **no** screens for seats, the chart, agent seats, the inbox or
the process views (`docs/decisions/CRADLE-DECISIONS.md` #38): every project's chart,
roles, domain and design differ. It ships the backend, the building blocks, the
response types, a reference prototype and this guide. You build the screens your
BRD needs from those parts.

The model behind the screens is `docs/reference/VIRTUAL-EMPLOYEES.md`: every agent
is a Buddy holding a seat on the chart, owned by the human seat above it, with
authority only by delegation from that seat; what it may not settle alone becomes
an item in that seat's inbox; work moves between seats through business events.

---

## 1. What you have to build with

| Part | Where | What it gives you |
|---|---|---|
| Endpoints | `VIRTUAL-EMPLOYEES.md` §2–§4, `INBOX.md`, `EVENT-DRIVEN-WORK.md` §9, `AUTHORIZATION.md` §6a | `/api/me/seat*`, `/api/org/*`, `/api/inbox*`, `/api/process/*` |
| Response types | `frontend/src/types/org.ts`, `inbox.ts`, `process.ts` | every response, typed from the services; never write your own |
| Seats | `lib/seats.ts`, `components/SeatGate.tsx`, `SeatChooser.tsx` | the seat choice and switcher (F7); `useActingSeatId()` — the seat acted in, also for a person holding one |
| Agent icon | `components/AgentIcon.tsx` | the robot that marks an agent everywhere (C9) |
| Paged lists | `lib/paging.ts` | `usePagedList(key, path, params)` → `items`, `total`, `hasMore`, `loadMore` — for every list endpoint (F12, `CRADLE-DECISIONS.md` #78); `Page<T>` |
| Schedules | `lib/schedules.ts` | `useSchedules(seatId)` (paged), `useCreateSchedule`, `useUpdateSchedule`, `useDeleteSchedule`; types `Schedule`, `ScheduleInput`, `ScheduleChanges` in `types/org.ts` |
| Inbox | `lib/inbox.ts` | `useInbox` (paged, with `total` for a badge), `useInboxItem`, `usePinnedProposal` (keeps the version the person opened), `useDecideItem`, `useSendMessage` (F8) |
| Setup assistant | `lib/setup.ts`, `components/ProposalCard.tsx` | `useSetupAssistant`, `useConverse`, `useApplyProposals`, and `<ProposalCard>` to show a proposal in plain words (F9) |
| Memory instructions | `lib/memory.ts`, `components/MemoryField.tsx` | `<MemoryField>` — an agent seat's four parts, Suggest and Save; `useSetMemory`, `useDraftMemory`, `MEMORY_PARTS`; types `MemoryInstructions`, `MemoryDraftReply` (`CRADLE-DECISIONS.md` #106) |
| Requests, errors, access | `lib/api.ts` `apiRequest`, `components/Refusal.tsx`, `lib/access.ts` | F1–F3, F6 |
| Rules and cases | `components/RuleText.tsx`, `components/CaseRef.tsx` | F10, F11; `CaseRef linked={useCan("org_process:read_case")}` for people who cannot open cases |
| Gating | `useCan`, `RequireCapability` | F4, F5 |
| Assistant panel | `components/AssistantPanel.tsx`, `components/ScreenProvider.tsx`, `lib/screen.ts`, `types/screen.ts` | the Screen Assistant beside every screen: `useScreenDescription`, `useFillableForm`, `FILLED_CLASS` and the `--ds-fill` token — see "The Assistant panel" |
| Reference prototype | `docs/guides/virtual-employees-frontend/reference-prototype.html` | the approved screens, clickable, with design notes; open it in a browser |
| Components | `frontend/src/components/ui/` | Dialog, Tabs, Badge, Alert, Select… |

The prototype is a **design reference, not code**: its data is mock, and its
"mock backend" plays the server's part (reach, limits, refusals in the server's
words) so the page can be clicked through. Copy its layout, wording and behaviour;
never its server logic, and never its keyword "setup assistant" — the real one is
the project's model behind `agent/setup_assistant.py`.

---

## 2. The rules

`FRONTEND-CONFORMANCE.md` has the rules every screen keeps (F1–F11). These are the
ones particular to virtual employees.

1. **The server decides reach.** A manager changes only what sits beneath their
   seat; an agent seat gets only what the seat above holds. Offer the action and
   show the refusal [F3] — never work out in the client what a move, appointment or
   delegation will be allowed. The seat page's `delegable` and `subscribable` lists
   are what to offer; the server checks again.
2. **One seat at a time.** Everything a person sees and may do is their seat's.
   Key every query by token, so a seat change never shows one seat's data under
   another; the seat gate offers the choice [F7].
3. **Approve the version on screen.** Render the proposal version the person is
   reading and send that one [F8]. `usePinnedProposal(item)` keeps that version on
   screen while the item polls: when the agent revises it, `revised` is true —
   announce it ("revised to version 3 since you opened this") and let the person
   move with `showLatest()`; never silently show or approve the latest.
4. **A message approves only from the person's own words.** Approval by message
   works only when the project installed a classifier (`agent/approval_classifier.py`),
   and only for what the person typed. Never send an agent's text, a document or a
   suggestion as the person's message, and never pre-fill the reply box with
   approving words.
5. **Rules are sentences.** A limit and a filter are shown as the sentence a person
   approved, the expression behind a disclosure [F10] — in the seat page, the
   process map's labels and the inbox alike.
6. **Hidden is shown as hidden.** `<resource>:(not visible to you)` is shown as it
   comes, never linked, hidden or guessed at [F11]. A case the viewer may not read
   is a 404: "Not found." [F3].
7. **The setup assistant proposes; the person applies.** Each proposal is a card the
   person confirms — render it with `<ProposalCard>` and the seat page's
   `event_descriptions` — and nothing is applied until their final click ("Apply"),
   and then only through `applyProposals` [F9]. With no assistant installed
   (`useSetupAssistant().data.installed === false`, or a 409 `assistant_not_installed`),
   offer the detailed seat page instead.
8. **Delegations and appointments change access.** They are `useAccessMutation`s
   [F6] — the person may have changed what their own seat's agents, or they
   themselves, can do.
9. **Agents look like agents.** Mark every agent — on the chart, the map, the
   inbox's "from", a conversation — with an icon distinct from people's initials
   [C9] — `<AgentIcon />`, the robot the prototype uses. Tell a **system agent**
   (`layer: "system"` — work about the system itself, under whoever runs it) from a
   **business agent** (`layer: "business"`) the same way everywhere they appear —
   one colour or badge from the design system, never a different icon
   (`EVENT-DRIVEN-WORK.md` §13, `CRADLE-DECISIONS.md` #61). It is a label: never hide
   or allow anything by it.
10. **Per-user mode only.** Register these routes only when `GET /api/health` reports
    `fabric_strategy: "per-user"`.

**Know the semantics before you promise anything** (learned building phase 1):
- Row filters on groups combine with OR: a seat in two groups sees rows either
  allows. To narrow one seat, restrict the seat itself (principal scope), not one of
  its groups.
- Not-found and not-permitted look the same (404) on purpose.
- Open inbox items stay with the seat they were raised to when an agent seat moves.
- A vacant seat's items go to the next occupied seat above.
- The inbox has no push: poll (`useInbox` does, every 30 s).
- Reporting lines are dated for audit, but there is no endpoint to show the history.
- Appointments have no schedule: someone who covers a position "on Fridays" holds it,
  and chooses it when they act in it.
- Spend covers the metrics capabilities declare in the ledger (`ledger={...}`), not
  model cost; a project that wants model cost declares it as a metric.
- An agent seat exists from the moment it is named, with nothing delegated: it can do
  nothing until settings are applied. If the person abandons the setup conversation,
  offer to retire the empty seat. There is no on/off switch — say "Apply", not "Turn on".

---

## 3. From the BRD to screens

| The BRD says | Becomes |
|---|---|
| The organization's structure (§3, §10) | The chart. Import a template (`/api/org/templates`) when one fits the domain, then adjust; map each template's *suggested groups* to the project's own groups (they are names, never grants) |
| Who manages whom, and who approves what (§3, §10) | Reporting lines; who may appoint (`org_holder:appoint`) and change positions (`org_position:*`) is a grant to their seat's group |
| Work an agent should take on (§5) | Agent seats beneath the person who answers for them, with delegations, limits, and the events that wake them — set up by conversation where an assistant is installed |
| Limits ("up to 25,000 a run"), confirmations, budgets (§10) | Limits on delegations, ask-first on outside actions (irreversible ones always ask), budgets and the item deadline |
| How managers watch the work (§3, §12) | The inbox (always), spend, the process map, case view and bottlenecks — each only if the BRD needs it |
| Several people holding one role, or one person several roles | Several holders on a position; the seat chooser and switcher |
| Whether a chart is kept in this system or another (§11) | Kept in Cradle for now; an HR sync is a project integration through the same services |

Raise as a 🔴 in §14 where the BRD is silent: who appoints, how long items wait
before going up, what a seat may spend, which outside actions may skip asking.

---

## 4. The screens

Each names its endpoints and the capability that gates it. Gate the route with
`RequireCapability` [F5] and each control with `useCan` [F4]. The prototype shows
every one; its dashed NOTE boxes mark where a rule applies.

### Seat chooser and switcher — signed-in, several seats
`GET /api/me/seats`, `POST /api/me/seat` (no capability). `SeatGate` shows
`SeatChooser` until a seat is chosen [F7]; a header switcher uses `useSeats()` /
`useChooseSeat()` and says which seat the person is acting as.

### Organization chart — `org_chart:read`
`GET /api/org/chart` returns a **flat list** with `reports_to`; draw a top-down
chart from it — the conventional form: a card per position with the holder's photo
or initials, name and title (`Holder` carries an email; take names and photos from
the project's own directory if it has one, else show the email and its initials); agent seats as smaller cards with the agent icon;
vacancies (`vacant`) as a dashed, colour-marked card saying where their items go
(`items_go_to` — the nearest occupied seat above, worked out by the server); the
person's own seat marked; collapsed below two levels with a count to expand; zoom,
pan, fit, search to centre. The prototype uses `d3-org-chart` (MIT); any library
that draws a tree from a flat list will do. Keep a list view as a text alternative.

A side panel for the selected box: holders and since when, reports to, directly
below, template origin, and the actions the person may take there:
- add a position beneath (`org_position:create`), rename and move
  (`org_position:rename`, `org_position:move` via `PATCH /api/org/positions/{id}`),
  retire (`org_position:retire` — refused while anything live sits beneath);
- appoint (`org_holder:appoint`) by finding the person with `GET /api/org/people?q=`
  (`org_holder:find`, granted with `org_holder:appoint`, `CRADLE-DECISIONS.md` #79):
  the tenant's people a page at a time, with the positions they hold and never their
  groups, so a manager needs no access to the directory — and end a holding
  (`org_holder:end`). Binding a group to a seat is an administrator's job, through the
  directory (`GET /api/admin/principals`, which finds positions by a word of their
  title, `kind: "position"`);
- import a template (`org_template:list`, `:read`, `:import`): pick one, preview
  its positions and suggested groups, choose where it goes beneath.

### My agents — `org_agent:list`
The agent seats beneath the person's seat: title, reports to, what it may do, its
limits as sentences [F10]. "New agent seat" (`org_agent:create`): a name, then the
setup conversation (below), or the seat page if no assistant is installed.

### Setting up and changing an agent seat by conversation — `org_agent:converse`
`GET /api/org/setup-assistant`, `POST /api/org/agents/{id}/conversation`. After the
name, the assistant asks what the agent should do in the person's words and offers
suggested replies; each proposal it returns comes back as a `<ProposalCard>` in
plain words with "The rule that runs" behind a disclosure, which the person accepts
or asks to change. A side panel shows what is agreed so far, and every later turn
sends those accepted cards with it — `useConverse(id).mutate({ turns, pending })`,
the proposals exactly as they came back — so the assistant never offers one again
(`CRADLE-DECISIONS.md` #70). The last step lists
everything — for a change, before and after — and only "Apply" applies it,
through `useApplyProposals` [F9], showing any refusal with `<Refusal>` and what did
apply. Changing an existing seat starts from a card of how it works now. Keep a
link to the detailed seat page.
After a new job (`describe`) is accepted, the assistant offers memory instructions to
match: a `memory` proposal, shown by `<ProposalCard>` under the four headings and
applied after the job, through `PUT …/memory`. When it names kinds of thing the
system does not link memories to yet (`missing`), the card says so — that is for
the developer to add, never for the agent to invent.

### Your assistant — `buddy:chat`
A person's own buddy (`VIRTUAL-EMPLOYEES.md` → "Buddies"): `useChat(() => ({ kind:
"buddy" }))`. Cradle's chat page opens on it — "Your assistant" — for anyone holding
`buddy:chat`, with the agent seats they manage still to choose. It works with what the
person may do in the seat they act in now; its cards and refusals are a seat chat's. A
person with no buddy, or without `buddy:chat`, is told so in the server's words
(`<Refusal>`). What another agent says in the chat — the Screen Assistant the buddy
consulted — is an `agent` item with `by` set: show the name above it. A "My access" page
may show the buddy (`GET /api/me/buddy`, `buddy:read`) and let the person withhold a
capability from it (`PUT|DELETE /api/me/buddy/withheld/{capability}`, `buddy:withhold`);
administrators' switches, budgets and group narrowing are `/api/org/buddies*`
(`org_buddy:*`).

### Talking to an agent — `org_agent:chat`
From "My agents", a chat with one agent seat, over AG-UI (`CRADLE-DECISIONS.md` #112):
`useChat(() => ({ kind: "seat", seatId }))` (`lib/chat.ts`). The agent answers from its
own memory and acts as itself, within what is delegated to it; mark it with
`<AgentIcon>`. While it works, `chat.activity` names what it is doing ("Searching
documents") — by tool name only. When it waits on the person chatting — an approval it
was refused into, a question it asked them — the reply ends with `waiting` items: render
each with `<InterruptCard>`, answered with `chat.answer` (#113). The same item is in
their inbox, so link it too; a correction of the proposal's arguments, and a proposal too
large to show, are decided there. A refusal before the stream (not managed, vacant seat)
is a `refused` item; show it with `<Refusal>`. Every chat names its agent.

### The Assistant panel — `org_screen_assistant:ask`
Every project has the Screen Assistant (`VIRTUAL-EMPLOYEES.md` → "The Screen
Assistant"), so every project shows the panel, always on and collapsible, beside the
signed-in screens: `<ScreenProvider>` once around them, `<AssistantPanel>` inside it.
Nothing is sent while the person moves between screens — the model is called only when
they send a message, which carries the current screen's description.

- **Each page describes itself** with `useScreenDescription({ page, record, menu, seat })`:
  the current screen only, never a history. `menu` lists only the screens this person can
  open — the only places help may link to — so build it from what the navigation shows
  them, never from a full route list. Always send it: a description with no `menu` tells
  the assistant it does not know what the person can open (`CRADLE-DECISIONS.md` #108).
- **A fillable form registers itself** with `useFillableForm(formId, fields, { title,
  initial })`, where `formId` is the form's declared id (`docs/guides/BACKEND-RECIPES.md` →
  "Fillable forms") and `fields` are only the fields it renders for this person — a field they may
  not see is never listed, so it never reaches the model. Bind each input to `values` and
  `setValue`; a value the person types is theirs (`typed_by_person`), and a fill keeps it
  unless they ask. Give a filled field `FILLED_CLASS` while `isFilled(name)` — a light
  tint (`--ds-fill`), never a warning colour; changing the field removes it.
- **Saving reports the fill.** Send `fillId` with the save; the save service calls
  `record_submit` (`docs/guides/BACKEND-RECIPES.md`), and what the person changed becomes a lesson.
  The person always submits, as themselves — the assistant never does.
- **Its messages.** A fill shows each value with where it came from ("Price: 120 — from
  the stock list") and **Undo fill**, which puts back what the fill replaced once the
  server has recorded it (`useFillableForm().undoFill()` does the same from the form). A
  fill for a form no longer open is shown, not applied. Refusals before the stream come
  in the server's words through `<Refusal>`: *not set up* ("…isn't set up for your
  company…") when the company has no System Administrator marked yet, *turned off*, or
  *no access* ("You don't have access to the Assistant yet. Ask your manager or your
  System Administrator…"). What the person may not see inside a form is the assistant's
  to say in its reply, plainly — the panel adds nothing. A *stopped* assistant says so in its reply. On a screen with no
  fillable form the panel offers help only ("Ask how to do something here.").
- **Through the person's buddy** (`CRADLE-DECISIONS.md` #115). For a person holding
  `buddy:chat`, the panel talks to their buddy with the screen (`{ kind: "buddy", screen
  }`) and says so; the buddy asks the Screen Assistant when the question is about the
  screen. The Screen Assistant's messages arrive with `by: "Screen Assistant"` — label
  them — and its fill as before; the buddy's own cards show as `<InterruptCard>`s. Anyone
  else talks to the Screen Assistant directly.
- **Style it** with the project's design; keep the parts above. Restyle or replace the
  panel freely — keep `lib/screen.ts` and `useChat` with a `{ kind: "screen" }` or `{ kind:
  "buddy", screen }` target (`lib/agui.ts`) as its transport. A fill arrives as the
  `fill_form` tool call, inside the consult's subagent when the buddy asked.

### Agent seat (detailed) — `org_agent:read`
`GET /api/org/agents/{id}`: what it may do (`delegated`, each with its risk and
limit), what it can actually do now (`effective`), what could still be given
(`delegable`), the events it works on (`subscriptions`) and could
(`subscribable`, in words from `event_descriptions`), budgets with this period's spend, the item deadline,
and what it does at its `tokens` cap (`compute_at_cap`: the seat's own choice or null;
`compute_at_cap_effective`: what applies). Writes:
delegate / revoke (`org_agent:delegate`, `:revoke`), limit
(`org_agent:set_condition`, a sentence plus an expression), ask first or not for
an outside action (`org_agent:preauthorize`) — always, or only under a **rule**, a
sentence plus an expression like a limit (`when`, `when_description`;
`CRADLE-DECISIONS.md` #95); show `preauthorized` (each key: null for always, or its
rule, with `set_by` as the setter's email) with `RuleText`, and say plainly a rule
never raises a limit; `asking` gives each delegated capability's `risk_class` and
`preauthorizable`, so each line says how the agent asks and "Set a rule…" is offered
only where `preauthorizable` — subscribe with an optional filter,
pile and stuck time (`org_agent:subscribe`, `:unsubscribe`), budgets
(`org_agent:set_budget`; `tokens` is the compute budget), optionally the choice at the
`tokens` cap — stop, measure, or the application's default
(`PUT …/compute-at-cap`, `org_agent:set_compute_policy`, `CRADLE-DECISIONS.md` #90; offer it
only if the application lets administrators override it) — deadline (`org_agent:set_deadline`), move — showing
`GET …/move-preview`'s `would_lose` before confirming (`org_agent:preview_move`,
`:move`) — and retire (`org_agent:retire`).
**Stop and resume** (`org_agent:stop` / `:resume`, `POST …/stop` with a reason, `POST
…/resume`; `CRADLE-DECISIONS.md` #92): a plain, always-visible control on the seat page,
asking for the reason in one line; show `stop` (who, why, since when, and whether
it is the seat or the whole tenant) as a banner, and mark stopped seats in the agent
list and on the chart. A tenant-wide stop and resume (`org_tenant:stop_agents` /
`:resume_agents`, `POST /api/org/tenant/agents/stop|resume`) belongs on an
administrator's page, never beside one seat's controls.
Show what the agent itself reads on every turn from `GET …/briefing`
(`org_agent:read_briefing`): `authority`, `open_loops` and `lessons` (what people
corrected, `CRADLE-DECISIONS.md` #97), plain text with `- ` list
lines — render it as written, as the agent's own account of its seat. Its `memory`
is the agent's memory instructions as it reads them.
**What it remembers** (`org_agent:set_memory`, `PUT …/memory`; Suggest
`org_agent:draft_memory`, `POST …/memory/draft`; `CRADLE-DECISIONS.md` #106): put
`<MemoryField seatId memory={seat.memory} editable={useCan("org_agent:set_memory")}
key={seat.id} />` on the seat page. It shows the four parts — Remember, Never
remember, Link it to, Look first — under the headings the agent reads, and until
any are agreed says what the agent does meanwhile. Suggest, offered only with a
setup assistant installed, fills a draft in place to edit and saves nothing; Save
saves all four, and all empty clears them. A seat's memory instructions add to the
fixed rules every agent follows; they never replace them.
Show its **activity** from `GET …/activity?days=7` (`org_agent:read_activity`): runs
per day split by what woke it (an event, a schedule, a pile, a chat), with failures
and tokens — a seat waking hundreds of times a day for nothing is the thing to spot.
Its runs, newest first, from `GET …/runs` (`org_agent:list_runs`, paged), each with
its case, outcome and tokens (`CRADLE-DECISIONS.md` #89).
**What people corrected** (`org_agent:list_corrections`, `GET …/corrections`, paged):
each correction's changed fields, before and after, the person and their note, and
whether it is taught; the same field corrected again and again is where the agent is
weak. **Withdraw** (`org_agent:withdraw_correction`) takes a wrong lesson back; it stays
listed, marked withdrawn.
**Would this be allowed?** (`org_agent:dry_run`, `POST …/dry-run` with
`{capability, arguments}`, `CRADLE-DECISIONS.md` #94): pick one of the seat's
delegated actions, fill its arguments as the agent would, and show the answer in
words — `allowed`; `needs_approval` and by whom (`approver`: the seat, its title and
holder); `refused` (not delegated, a spent budget, the compute cap, the event limit);
`stopped`. Show the `reason.detail`, and a limit by its `description`, never its
expression alone. Nothing is done: say so beside the button.

### An agent's schedules — `org_schedule:list`, changes `org_schedule:create` / `update` / `delete`

On the agent seat page. Each schedule shows its instruction, its `description` and
its **next runs in the viewer's time zone** — the dates are what will happen, the
description only labels them. Show who created it (the agent itself, or a person).
Deleting asks for confirmation; it stops the schedule for good. A refusal (too
frequent, too many, not your seat) is shown with `<Refusal>`. Agents also manage
their own in chat, so refetch the list when the page regains focus.

### Inbox — `inbox:list`
`useInbox("open" | "all")`: kind, title, raised by (with the agent icon), case
[F11], due or overdue. An item whose `addressed_to_id` differs from
`useActingSeatId()` is one they cover for a vacant seat — say "for <addressed_to>
(vacant)". Most
urgent first, as the server sorts them. A `gap` item is an agent saying something
is missing from its world: show its `topic` and, when `times_raised` is above 1,
"reported N times" — the count is the point.

### Inbox item — `inbox:read`, decisions `inbox:decide`, messages `inbox:message`
`useInboxItem(id)` with `usePinnedProposal`: the proposal on screen — capability with its risk, the
arguments in plain labels, the agent's reasons — with earlier versions behind a
disclosure; the conversation; what ran; and what the agent did (from the audit
log). Correcting offers **"Teach the agent this"**, ticked by default (`teach` on the
decision, `CRADLE-DECISIONS.md` #96), only when the proposal's `learns` is true — untick
for a one-off; once approved, show the
item's `correction` as "learned from your edit" (or "kept, not taught"). Offer "Would
the agent be allowed this now?" on the proposal (the dry run above,
for the item's raising seat) — useful after a limit changed. Approve version N,
Correct (edit the arguments into a new version), Reject,
Take over — through `useDecideItem` with the version on screen [F8]. A refused or
escalated approval says so. Items with nothing to approve (a question, a budget
warning, a stuck case, a vacancy) offer reply, **Take over** ("I'll handle it") and
**Reject** ("no"). There is no separate "close": label the buttons by what they
record, since the item's history will say "taken over" or "rejected".

### Spend — `org_agent:read_spend`
`GET /api/org/spend?period=day|week|month`: per agent seat and metric, the amount
against its budget; totals per metric. Metrics are the project's
(`ledger={"payment_total": "total"}`) — label them in its words.

### Process map — `org_process:read_map`
`GET /api/process/map`: seats and edges, computed from what actually runs. Draw it
as **swimlanes** — one lane per person answering for agents, work flowing left to
right as on a workflow canvas, laid out by a graph library (dagre or elkjs; React
Flow in a React project). Event edges labelled with their filter's sentence;
limits, confirmations and asking-up as badges on the agent card rather than lines
crossing the lanes; work waiting from `GET /api/process/bottlenecks` on the card.
Clicking a card highlights its path and shows what wakes it, what it wakes, and
when it goes up. Always include a table of every connection [C14].

### Case view — `org_process:read_case`
`GET /api/process/cases/{case}`: the history of the record and of records handled
with it, each step's seat (agent icon for agents) and whether it ran from an inbox
approval; refusals; inbox items; who is working on it now; where it stands. Every
reference through `CaseRef` [F11].

### Bottlenecks — `org_process:read_bottlenecks`
Waiting work per seat and pile (counted to 100, "100+" beyond; "—" when a pile
could not be counted, never 0), stuck counts, oldest; open and overdue items per
seat and kind.

---

## 5. Data layer

Follow `frontend/CLAUDE.md`: per-page `api.ts` and `hooks.ts`, requests through
`apiRequest` [F1], types from `src/types/org.ts`, `inbox.ts`, `process.ts`.

- **Query keys** under roots — `["org", …]`, `["inbox", …]`, `["process", …]` —
  each ending in the token, so one invalidation refreshes a family and a seat
  change can never mix seats.
- **Writes return little.** Refetch rather than patching the cache.
- **Lists are paged** — My agents, schedules, the inbox, templates and the people to
  appoint answer `{items, next_cursor}`; read them with `usePagedList` and offer the
  next page [F12]. The people list for appointing shows a page before anyone types;
  typing (debounced) narrows it.
- **Capability keys in paths** contain `:` — `encodeURIComponent` them
  (`/delegations/${encodeURIComponent(key)}`), as `lib/setup.ts` does.
- **The chart** arrives flat; build the tree in the client with a `useMemo` or let
  the chart library do it.

---

## 6. Tests every project writes

- A person holding two seats sees the chooser before any page; switching reloads.
- Approve sends the version on screen; after the agent revises, the old version's
  approval shows the 409 and the new version is offered.
- A refusal (reach, delegating what the seat above lacks) renders verbatim and the
  dialog stays open.
- A limit and a filter show their sentence; the expression is behind a disclosure.
- A hidden case reference is not a link; an unreadable case shows "Not found.".
- Setup by conversation: a proposal applies only after the final confirmation, a
  refusal mid-apply says what did apply, and with no assistant installed the seat
  page is offered.
- Memory instructions: Suggest fills the field and saves nothing; Save sends the
  edited parts; a refusal shows verbatim.
- Delegations and appointments refresh entitlements.
- `jest-axe` passes on each screen.

Then `make audit` (Task 10, F1–F11) and the checklist (C1–C5, C9–C15) in the PR.
Mock `lib/api.ts` (or `fetch`), never the hooks — `frontend/tests/inbox.test.tsx`
and `setup.test.tsx` show the pattern.
