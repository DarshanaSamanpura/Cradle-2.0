# AGENT-RUNTIME.md — the reference agent runtime

> **Reading this file.** Each `##` section stands alone — read the one for the piece you
> are working on (the four plug-in points, who acts with what authority, what an agent
> is told, memory, buddies, the Screen Assistant, documents, run records, safeguards).

**Status:** 🟢 built — chat and agent seats (2026-10-06, `CRADLE-DECISIONS.md` #45), the setup
assistant and the approval classifier (2026-10-07, `CRADLE-DECISIONS.md` #46).

Cradle wires the SDK itself. A fresh project with a provider key in `backend/.env` has
agents that chat and agent seats that work on events, with no project code written. A
project replaces a piece only for a reason it records in `AGENT.md` §7 → Models.

## The four plug-in points

| Plug-in point | Reference | Model setting | Installed | Replace with |
|---|---|---|---|---|
| Chat with a person | `agent/runtime/chat_handler.py` | `MODEL` (or routing) | `make_handler` in `agent/chat.py`, when a provider key is set | your own `ChatHandler` returned from `make_handler` |
| An agent seat doing its job | `agent/runtime/seat_handler.py` | `SEAT_MODEL` | at startup (per-user) when a provider key is set and nothing is installed | `agent.seats.runtime.install_handler(yours)` at import |
| Setting up an agent by conversation | `agent/runtime/assistants.py:LlmSetupAssistant` | `SETUP_ASSISTANT_MODEL` | same | `agent.setup_assistant.install(yours)` at import |
| Reading an approval written as a message | `agent/runtime/assistants.py:LlmApprovalClassifier` | `APPROVAL_CLASSIFIER_MODEL` | same | `agent.approval_classifier.install(yours)` at import |

An empty model setting falls back to `MODEL`, and to routing when `LLM_ROUTING_MODELS`
and `LLM_ROUTER_MODEL` are set (`agent/runtime/llm.py`, `docs/protocols/LLM-ROUTING.md`).
Startup installs the reference only where nothing is installed, and uninstalls only
what it installed (`agent/runtime/install.py`). Without a provider key, chat answers
with `EchoHandler`, agent seats do not run, there is no setup assistant, and inbox
items are decided by button.

**`make audit` says so.** In per-user mode it prints notes — never failures — when no
provider key is set, and for each plug-in point the project replaced, which §7 →
Models should explain (`backend/scripts/audit_runtime.py`).

## Who acts, and with what authority

**Chat is how a person works with their own agents** (`VIRTUAL-EMPLOYEES.md` §6), over
AG-UI (`CRADLE-DECISIONS.md` #112). Each message is one AG-UI run, posted to an agent seat
the caller manages — or to their own buddy, `POST /api/agui/buddy`, which runs the same
way (below):

```
POST /api/agui/seat/<seat>   an AG-UI RunAgentInput — the last message is the person's:
                             {"threadId": "…", "runId": "…", "messages": [{"id": "m1",
                              "role": "user", "content": "pay the Acme invoice"}], …}
```

- The route resolves the seat through `org_agent:chat` before the stream starts, so a
  refusal (403), an unknown seat (404) or a vacant one (409, `code: "seat_vacant"`) is
  an HTTP answer, never an error mid-stream.
- Every turn rebuilds the agent's principal from the database through `AgentAdapter`.
  A delegation revoked a moment ago is gone from this turn's tools, and from what the
  agent is told it may do (below).
- Tools run **as the agent**: only its delegated capabilities, its limits and ledger,
  and the risk gate. An `irreversible` or `external` call becomes an item in the
  owner's inbox; the agent is told to say so. When that owner is the person chatting,
  the run ends waiting on them: an AG-UI interrupt per item, answered in the chat's next
  run as if in the inbox (`CRADLE-DECISIONS.md` #113).
- The agent answers from its seat's fabric (`positions.fabric_name`). The SDK history
  key is `<person>:<seat>:<thread>`, so two people talking to the same agent keep
  separate conversations over one memory. Only the person's new message is read; the
  history a client sends is ignored.
- The stream shows each tool the agent uses by name and a status line — never its
  arguments or result — and the run's end: `RUN_FINISHED`, or `RUN_ERROR` with a code
  (`stopped`, `budget`, `timeout`, `unavailable`). A run is capped in and out
  (`agent/agui/limits.py`).

There is no chat with no agent named (#112). The single-fabric starter has one agent,
`POST /api/agui/agent`, on the shared fabric with the memory tools only; its prompt says
it cannot see or change records and runs no schedules (`CRADLE-DECISIONS.md` #84).

**An agent seat woken by an event** runs on a worker thread, with the case claimed:

1. The seat's title, job (`positions.description`) and fabric are read (`agent/seats/profile.py`).
   The job is the seat's standing instruction: set when the seat is created
   (`POST /api/org/agents`, or an org template's `description`) and changed by its
   manager (`PUT /api/org/agents/{seat_id}/description`, `org_agent:set_description`,
   or a setup assistant's `describe` proposal) — `CRADLE-DECISIONS.md` #66.
2. A fresh agent is built on its own event loop with the seat's delegated tools, and
   given the event's ids only — never the body. It reads the record through its tools.
3. Each tool call goes through `work.call` (the same gate) and renews the claim.
4. The run is bounded by `SEAT_RUN_TIMEOUT_S`; its summary line is logged.

## The setup assistant and the approval classifier

Both are one LLM call through the SDK's client, with a single reply tool for
structured output; neither has memory or tools.

- **The setup assistant** gets the seat's facts — what it holds and could be given,
  each capability's risk and argument names, the events it could hear, its piles,
  budgets and inbox deadline — and answers with text, up to four suggested replies
  and at most one proposal. The service checks the proposal against the same rules
  as the seat's endpoints (`services/agent_seats/_proposals.py`); one that fails
  becomes a sentence saying why. Nothing is applied: the person applies it.
- **The approval classifier** sees the person's message and nothing else — not the
  proposal, not the agent's words — and answers through a verdict tool. No clear
  verdict, an unknown one, or plain text is `neither`, and `neither` never runs
  anything (`INBOX.md` §5).

**No model call holds the database** (`CRADLE-DECISIONS.md` #47). A unit of work takes its
connection on first use, the conversation endpoint reads the seat in one short
transaction and checks the proposal in another, and `post_message` classifies the
message before it locks the item. While a model answers, nothing holds a pool slot,
a row lock or a snapshot. Keep it that way in any replacement: call the model
before your first query, or between two transactions, never inside one.

## Scheduled work

A schedule's wake-up reaches the same seat handler as an event's, with case
`org_schedule:<id>`; the reference handler opens the turn with the schedule's
instruction and when it was due (`agent/seats/schedules.py`). Every agent also has
the platform tools `schedule_my_work`, `list_my_schedules`, `change_my_schedule`
and `delete_my_schedule` beside `ask_owner` — always on, the seat always its own —
unless `AGENT_SCHEDULING=false`. See `EVENT-DRIVEN-WORK.md` §12. And
`wait_for_outside_reply`: once its part is done and the case waits on someone
outside, the agent says for how long, and is not woken for that case until then
(`EVENT-DRIVEN-WORK.md` §7, `CRADLE-DECISIONS.md` #69). Waiting on a person needs no
tool — Cradle records it when a run leaves an open item.

## The organization's clock

Every turn — chat, an event's wake-up, a schedule's — tells the model the time:
the seat and personal prompts end with a `## Now` section whose `{current_time}`
and `{business_timezone}` `run_turn` fills in on each turn through the SDK's
`app_context`, so a session kept between turns never reads a stale time
(`agent/runtime/prompts.py` `NOW`, `CRADLE-DECISIONS.md` #72). The time is the
organization's, `BUSINESS_TIMEZONE`, and a time with no zone means that zone — to
the model as to the schedules. A replacement handler that builds its own prompt
adds `NOW` and goes through `run_turn`, or the model guesses the date.

## What an agent is told it may do

Every agent seat's turn — chat, an event's wake-up, a schedule's — carries a
`## What you may do` section, generated on that turn from the seat's resolved
permissions, never written by hand (`agent/seats/authority.py`, `CRADLE-DECISIONS.md`
#86):

- each tool it is offered, by the first sentence of its description, with a `Limit:`
  line per condition in the words a person approved it as (`condition_description`),
  inherited ones included;
- `Asks first` on each call that goes to its owner — `irreversible`, `external` and
  not pre-authorized, or unclassified (the gate's own rule, `limits.needs_confirmation`),
  and `Pre-authorized` on an `external` one it may use alone;
- the platform tools every agent holds, on one line, and the project's gap topics
  for `report_gap` (`CRADLE-DECISIONS.md` #88);
- the fields hidden from it and the resources where it sees only some records;
- each budget with what is used this period and what is left;
- and that anything not listed is outside its seat: ask the owner.

`seat_prompt` carries the `{authority}` placeholder; `SessionSpec.context`
(`agent/runtime/seat_context.py`) fills it, with the time, on every turn through the
SDK's `app_context`, on a worker thread. A chat session kept between messages is
therefore told a changed limit on its next turn. If reading it fails, the section
reads `(not available this turn)` and the turn goes on. So a job description
describes the work, not the permissions: those are told from the database and stay
true when a manager changes them. A replacement handler that builds its own prompt
passes a `SeatContext` too, or its agent is not told its limits.

## What an agent is waiting on

Beside it, every turn carries `## What you are waiting on` — the seat's open loops,
read on that turn from what it has already left behind; nothing new is recorded
(`agent/seats/open_loops.py`, `CRADLE-DECISIONS.md` #87):

- each open inbox item it raised — a question, an approval it waits for (beyond its
  limits or needing confirmation), a spent budget, a gap it reported — and each
  `stuck` item raised about it, with how long ago;
- each case it said waits on someone outside (`wait_for_outside_reply`), with the
  reason and until when;
- each of its live schedules with its next run — how an agent promises to come back.

The loops of the case the run was woken for come first, marked `This case`; a chat
turn has no case. At most 25 are listed, then a count. The section ends with the
rule: do not ask, request, report or schedule again what is listed — add to it, or
wait. Without it an agent woken again on a case did not know it had already asked.

## What people corrected

Every turn also carries `## What people corrected` (`agent/seats/lessons.py`,
`CRADLE-DECISIONS.md` #97): the five newest corrections a person made to the seat's
proposals before approving them (#96) that are marked to teach, not withdrawn, and for
capabilities the seat still holds — each as "When you use <tool>: <field>: you wrote X,
<person> changed it to Y — "<their words>"", ending "Do what these say next time,
unless the case is different." It is read from the record on the turn, so a lesson is
there as soon as it is kept and gone the turn after it is withdrawn. Older lessons live
in the seat's HippoDb fabric: the `teach_corrections` job writes each one there as a
`LESSON` concept after its approval committed, retrying while HippoDb is down, and a
withdrawn lesson the fabric already holds gets a `withdrawn` fact (HippoDb deletes
nothing; migration 0027 records it as `unlearned_at`).

## What an agent remembers

Every seat turn also carries `## What you remember` (`{memory}`, `agent/seats/memory.py`,
`CRADLE-DECISIONS.md` #106): the seat's memory instructions, agreed with its manager, under
the four headings Remember, Never remember, Link it to and Look first — an empty part
reads "Nothing agreed for this part." With none agreed it reads "No memory instructions
are agreed for you yet…", telling the agent to keep only what its job plainly needs and
to ask. Read from `positions.memory` on every turn (`SeatContext`), so a saved change
reaches the next turn. They add to `role.py`'s deduplication and anchoring sections and
never replace them. The Screen Assistant's turns carry its own under its fixed rule
(remember methods, never one person's values), which they add to and never set aside
(`ScreenContext` with the seat's id).

The setup assistant drafts them: `SetupContext` carries `memory`, `anchors` (the declared
kinds, from `agent/seed/anchors.py`), `open_loops` and `gap_topics`, and a `memory`
proposal is checked like any other — links only to declared kinds, the others listed as
`missing`; one identical to the current instructions, or empty, is refused.
`draft_agent_memory` asks it once with a fixed request and returns the draft unsaved.

**A manager sees the same text.** `GET /api/org/agents/{seat_id}/briefing`
(`org_agent:read_briefing`, under the reach rule of reading the seat) returns
`{"authority", "open_loops", "lessons", "memory"}` exactly as the agent reads them, with
no case (`agent/seats/briefing.py` builds them, for the prompt and the endpoint).

## A person's buddy

A buddy (`CRADLE-DECISIONS.md` #114, `VIRTUAL-EMPLOYEES.md` §3) is a seat chat with two
differences. Its principal on every turn is `buddies.for_person(agent, person)`: its own
permissions — every live capability less what is withheld, usable only for its person —
intersected with the person's in the seat they act in now, plus `AGENT_INBOX`; so what it
is told it may do, and the tools it is offered, are that seat's. Its prompt is
`buddy_prompt` (`agent/runtime/prompts.py`): the person's own assistant, chat only — asked
for scheduled or event-driven work it declines kindly and says where that work goes — whose
one memory keeps methods, not values.

Every buddy session has `ask_screen_assistant` (`agent/runtime/consult_tool.py`, #115). On a
turn sent from a screen the person may ask about (`ChatTarget.consult`, resolved by the
route), the turn binds a `ConsultScope`: the tool runs one Screen Assistant turn through
the same handler, as the person — their words untouched, the buddy's note on a labelled
line — and queues what it streams on the buddy's outbox, which `agent/agui/events.py`
sends as a subagent of the consult's tool call (`SUBAGENT_STARTED` … `SUBAGENT_FINISHED`,
every event tagged with its `subagentRunId`). Its answer is the tool's result. Once per
turn; with no screen, or a person who may not ask, the tool says why and the buddy answers
alone. The Screen Assistant's run is its own, requested by the person, in the buddy's
thread and run.

## The Screen Assistant

The company's Screen Assistant (`CRADLE-DECISIONS.md` #99, `VIRTUAL-EMPLOYEES.md` §3)
is talked to through the chat handler like any seat, with three differences: a session
per person and open form (`screen:{seat}:{user}:{form}`), so one person's turn never
waits on another's on the same memory; no shared conversation log
(`SessionSpec(log_conversations=False)` — the SDK would otherwise write every turn into
the fabric whatever `manifest_fn` is for); and its own prompt (`screen_prompt`): it only
reads and suggests, and remembers methods, never one person's values.

The Screen Assistant's principal on every screen turn is built for the person asking
(`screen_principal`, `Principal.for_person`, #104): a tool reads only what both it and
the person may. Its prompt's `{access}` section, filled every turn by `ScreenContext`, says
what that person may not see and how to answer when it matters (#105). A screen turn is a
**form turn** only when `screen_target` found the screen's form
declared (`agent/screens/forms.py`) and the person holding its `opens_with` (#101);
`ChatTarget.form_id` then names it. Its session has exactly the form's tools the seat
holds, marked always on, and `fill_form` — `SessionSpec(discover_more=False)` leaves out
`discover_more_tools` — and every call is checked against the form's list before the
gate (`_Acting.only`). The turn starts with the form's title, so recall starts from it;
the prompt names the form. Any other screen turn is help only: memory, the document
tools below and no others, and a prompt that looks the answer up in the project's manual
first (#107) and links only to screens in the description's menu. The session is rebuilt
when the seat's tools for the form change. A form turn's prompt also lists what people
changed in that form's fills (`{lessons}`, read on every turn by `FormLessons`, #102).

Each turn is the screen, rendered as fenced data (`agent/screens/description.py`), then
the person's message. On a form turn the session also has one runtime tool, `fill_form`
(`agent/runtime/fill_tool.py`, always on; not a capability — it changes only what the
person's screen shows). The turn binds its scope — seat, person, form — in the turn's
own context (`Turn.bind`), and the tool queues each recorded fill in `Turn.outbox`;
`_stream` yields those as `StreamEvent`s beside the text, and the chat route sends
each as an SSE event of its own type (`fill`, #100). Every other handler's stream is
text only.

## Documents a seat knows

A project names, in its own `agent/knowledge.py`, the documents a seat kind or template
position knows (`CRADLE-DECISIONS.md` #103) — the Screen Assistant's manual, a supplier
policy for an AP clerk. They are read from the documents, never kept as memories (#107):

- **The index.** The `document_index` job (`agent/seats/document_index.py`) splits each
  declared document by heading (`agent/seats/documents.py`) and keeps one row per section
  in `document_sections`, in the app's PostgreSQL with pgvector (migration 0035): a new
  section is inserted, a changed one updated, a removed one deleted — except in a tick
  where a declared path cannot be read, which deletes nothing. It then embeds, outside any
  unit of work (#47), the sections not yet embedded by `EMBEDDING_MODEL`
  (`agent/runtime/embeddings.py`, through litellm with `LLM_CALL_TIMEOUT_S`), each as its
  name and text; a failed call is tried again next tick. Each row records its model, so a
  new model embeds everything again and vectors of two models never mix.
- **The tools.** A session of a seat that knows documents — chat, a seat's run on an event
  or schedule, the Screen Assistant — has `search_documents(question)` and
  `read_document(section)` (`agent/runtime/document_tools.py`), always on. Like
  `fill_form` they are runtime tools, not capabilities: they read only the documents named
  for that seat, nothing from the records. A search returns the three nearest sections
  with their text (cut at 4,000 characters; `read_document` gives the rest); with no
  model, nothing embedded by it yet, or a failed embedding call, it returns the contents
  instead, to open by name. A seat that knows no documents has neither tool. Both tools
  say that what is read is looked up, never remembered — memory keeps at most the
  section's name, never a copy that would go stale (#108).
- **Language.** A question finds sections written in its own language; across languages
  it mostly does not. On Garage Desk's English help, `text-embedding-3-small` put the
  right section first for 13 English questions in 14, but Sinhala questions rarely found
  it. A project serving another language keeps its documents in that language too.

## What an agent's runs record

Every run of an agent seat leaves one row in `seat_runs` (`agent/seats/runs.py`,
`CRADLE-DECISIONS.md` #89): a wake-up by an event, a schedule or a pile — trigger
`event`, `schedule` or `sweep`, with its key, case and correlation id — and every
chat turn with the seat (`chat`). Each row says when the run started and finished,
how it ended (`done`, `failed`, `timed_out`, or `refused` when a stage B switch
turned it away) and what it used: model rounds, input and output tokens as the
provider reported them, tool calls, and writes (calls to a capability that is not a
read). A chat run also records who asked (`requested_by`, #99). A person's own chat,
with no seat, is not recorded.

The counting needs nothing from a handler. The seat runtime and the chat handler
open the run; `session.py` wraps the model client (`agent/runtime/metering.py`), so
each round adds its tokens, and the tool adapter adds each call — through one
context variable. A project's own handler that uses `open_session`/`run_turn` and
`work.call` is counted the same way. The router's short call that chooses a model
is not counted. Recording never fails a run. Rows are kept `SEAT_RUNS_KEEP_DAYS`
(30).

The same wrapper keeps the **compute budget** (`CRADLE-DECISIONS.md` #90, `INBOX.md`
§8): each round's tokens go to the seat's `tokens` ledger, and before each round a
seat that stops at its `tokens` cap is checked — over it, the round is refused
(`ComputeExhausted`), `run_turn` ends the turn with `compute.STOPPED`, and the run is
`refused` with `refused_why = 'tokens'`. The seat runtime and the chat handler check
the same before a run starts, so a seat at its cap makes no model call at all. A
project's handler gets this for free; one that calls a model some other way is not
counted.

A manager reads them for a seat they manage: `GET /api/org/agents/{seat_id}/activity?days=`
(`org_agent:read_activity`; 1–90 days, default 7) sums runs, failures, time-outs,
refusals, rounds, tokens, tool calls and writes per day — the organization's day —
and trigger; `GET /api/org/agents/{seat_id}/runs` (`org_agent:list_runs`) pages the
runs themselves, newest first.

## What every agent takes from the SDK

The memory tools, `discover_more_tools` and Cradle's `memory_anchor`. Never `os_*` or
`calc_*` (`CRADLE-DECISIONS.md` #12). Project tools are discovery-gated: the model is offered
one when HippoDb ranks it for the message, and can ask for more with
`discover_more_tools`. A project tool's input schema is read from its handler's
signature (`agent/runtime/tools.py`), so keep handler parameters typed and describe
them in the tool's description.

## Safeguards (`docs/protocols/SDK-LINKAGE.md`)

| Setting | Default | Bounds |
|---|---|---|
| `SDK_INIT_TIMEOUT_S` | 45 | creating, seeding and indexing a fabric, building the agent |
| `CHAT_TURN_TIMEOUT_S` | 120 | one chat turn, all rounds and tool calls |
| `SEAT_RUN_TIMEOUT_S` | 300 | one agent seat's run on an event |
| `LLM_CALL_TIMEOUT_S` | 90 | one LLM round (`litellm.request_timeout`) |

A turn that runs out of time ends with a message, never a hung connection. A fabric
deleted mid-session (`FabricNotFoundError`) is recreated and the person asked to repeat.
A new fabric gets the domain seed (AGENT.md §4) on first use, once: opens that arrive
while it is being seeded wait for that seeding, and a build that times out leaves it
running to finish (`CRADLE-DECISIONS.md` #83). `manifest_fn` is always
passed, so `conversation_log` is written — except for the Screen Assistant, whose
sessions switch off only that write (#99).

## Replacing a piece

Keep what the reference guarantees: tools only through `AgentAdapter` as the agent, the
routing if/else, `index_tools()` once per turn, the timeouts, `manifest_fn`, and the
`FabricNotFoundError` recovery. Test with the fakes in `backend/tests/runtime/fakes.py`:
the SDK's own agent runs, with the LLM and HippoDb faked.
