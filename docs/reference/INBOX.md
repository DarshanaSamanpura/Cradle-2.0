# INBOX.md — the inbox, the risk gate and budgets

> **Reading this file.** Read the section you need, found by its heading (`## 5.`).
>
> | To work on | Read |
> |---|---|
> | What reaches the inbox · its tables | §1 · §2 |
> | The risk gate — when an agent's call waits for a person | §3 |
> | Raising an item · deciding one | §4 · §5 |
> | Deadlines, escalation and vacancies | §6 · §7 |
> | Budgets | §8 |
> | Who may do what | §9 |

> **Status: decided and built, 2026-10-04.** Written for Major Task 4 of the
> virtual employees phase; it makes buildable what `VIRTUAL-EMPLOYEES.md` §4 and
> §6 and `CRADLE-DECISIONS.md` #22, #23 and #25 decided. The developer agreed the whole
> design and the recommended answer to each question in §11 (`CRADLE-DECISIONS.md` #31).
> Sections say what is built as it lands.

**As built (2026-10-04) — commit 1 of 4, items and the risk gate.** Migration
`0005_inbox`; the risk gate in `agent/authz/limits.py` (`ConfirmationRequired`,
and `SentToOwner` as the parent of both refusals, carrying the refused call's
correlation id); pre-authorization (`org_agent:preauthorize`, external only);
the adapter turning a refusal into an item (`services/inbox/_refusals.py`,
reachable only from the adapter, so `beyond_limits` and `confirmation` cannot be
forged) and offering `ask_owner` to every agent as a platform tool; `inbox:ask`
and `inbox:reply` held by every agent seat; `inbox:list`, `inbox:read` and
`inbox:decide` (approve, correct, reject, take over) at `/api/inbox`, executing
as the person in a savepoint (an outside call after the decision commits, #76),
every attempt recorded. An approval that fails because the person lacks the
capability moves the item up, as §5 says.
`GET /api/inbox` lists open items by default, and every state with `?state=all`;
the list and an item both name the raising agent seat by title
(`raised_by_seat`) and id (`raised_by_seat_id`), and the seat they wait on
(`addressed_to`, `addressed_to_id`) — the person's own, or a vacant one they cover.

**As built — commit 2 of 4, conversations and approval by message.**
`POST /api/inbox/{id}/messages` (`inbox:message`) is a person's message, the
only thing ever classified; `agent/approval_classifier.py` is the seam — the
reference classifier once an LLM key is configured (`AGENT-RUNTIME.md`), off
without one, a failing or unsure classifier answering "neither". A message approves only its `version_seen`, and only while that is
current; the approving message's number is kept on the execution. Agents answer
with `reply_to_owner` (`inbox:reply`) — revising the proposal is a new version,
never a decision — and read their items with `read_my_item` (**`inbox:follow`**,
added to what every agent holds: an agent that cannot read what its owner said
cannot answer it). Tested against approval text in the agent's replies, in a
document it passed on, in a tool result it echoed, and a revision racing an
approval.

**As built — commit 3 of 4, deadlines, escalation and vacancies.** The job runner
(`agent/jobs.py`) — one thread per backend process, every `JOBS_INTERVAL_SECONDS`
(60; 0 is off), a failing job logged and retried, never stopping the others —
runs `services/inbox/_deadlines.escalate_overdue`: open items past their
deadline move one seat up, `FOR UPDATE SKIP LOCKED` so replicas never move the
same item twice, the deadline restarting from the raising seat's setting
(`org_agent:set_deadline`, 1 hour to 90 days); at the top of the chart an item is
marked overdue once (migration `0006`). Vacancies resolve when read: a person
sees the items of their own seat and of every vacant human seat beneath it with
no occupied seat between. Ending a holding that leaves agents reporting to a
vacant seat raises one `vacancy` item for the seat above, naming them;
appointing someone closes it; retiring a seat hands its open items up.

**As built — commit 4 of 4, budgets and facts.** `seat_budgets` (migration `0007`),
set with `org_agent:set_budget` at `PUT /api/org/agents/{id}/budgets/{metric}/{period}`
(a null cap removes it), resolved and cached with the seat's permissions and
invalidated by trigger. The gate refuses an agent's call while any of its
budgets is spent (`BudgetExhausted`: one `budget` item per budget and period, no
proposal — the answer is the cap); the `budget_warnings` job raises the warning
at the threshold, once per budget and period whichever replica gets there
first (`budget_alerts`). `ledger={"messages_sent": 1}` counts calls. Spend rolls
up at `GET /api/org/spend` (`org_agent:read_spend`) over the agent seats a
person manages, and each agent seat's page shows its budgets with this
period's spend. `@fact` (`agent/authz/facts.py`): only the facts a condition
names are computed, each in its own savepoint, a failing one absent and its
condition failed; an unknown fact is refused when the condition is written.
Also: deadline escalation now clears a backlog in one tick, in short batches;
and opening an item that moved above you says so (409) rather than "not found".

**In one paragraph.** When an agent may not settle something alone, the gate
stops the call and the system opens an **item** in its owner's inbox, holding
the exact call the agent wanted to make as a versioned **proposal**. A person
reads it, talks to the agent about it, and decides: approve, correct, reject or
take over. Approving **executes the proposal version the person saw, as the
person**, through the same gate. Items not decided by their deadline move up
the chart. Budgets stop an agent that has spent its allowance and tell its owner.

---

## 1. What reaches the inbox 🟢

| Kind | Raised by | When |
|---|---|---|
| `beyond_limits` | the gate (`BeyondLimits`, Task 3) | an agent's call fails one of its conditions |
| `confirmation` | the gate (`ConfirmationRequired`, §3) | an agent calls an `irreversible` or `external` capability that is not pre-authorized |
| `question` | the agent, deliberately | it needs its owner: "no PO for invoice 4471 — chase the care home?" (`VIRTUAL-EMPLOYEES.md` §8, step 2) |
| `budget` | the gate (§8) | a seat crosses its warning threshold, or hits its cap |
| `vacancy` | the chart (§7) | a seat with agent seats beneath it falls vacant |
| `stuck` | the sweep (`EVENT-DRIVEN-WORK.md` §7) | a case has waited longer than its subscription allows |
| `gap` | the agent, deliberately (§4) | something its work needs is missing from its world — a list, a rate, a record (`CRADLE-DECISIONS.md` #88) |

`question` is new here. `VIRTUAL-EMPLOYEES.md` §6 lists only escalations and
confirmations for the first phase, but its own worked example needs an agent
to ask up when something isn't its capability. With no agent-to-agent work
this phase, "up" is the agent's only way out, so it has to exist (§11, Q1).
Stuck-state and judgment-layer alerts arrive in later tasks, as more kinds.

## 2. The data 🟢

Four tables, all in one migration.

```sql
inbox_items (
  id, tenant_id,
  kind,                 -- §1
  addressed_to,         -- the seat it belongs to: the agent seat's parent at raise time,
                        -- changed only by deadline escalation (§6)
  raised_by_seat,       -- the agent seat (null for vacancy items)
  raised_by,            -- the agent principal (null for vacancy items)
  title,                -- one line, written by the agent or the system
  case_ref,             -- e.g. 'invoice:4471' — free text until Task 5's case journal
  correlation_id,       -- the refused call's correlation id: "what the agent did" (§4)
  dedupe_key,           -- seat + capability + arguments hash: a retry reuses the open item
  state,                -- open | approved | rejected | taken_over | cancelled
  deadline, created_at, resolved_at, resolved_by, resolution_note
)

inbox_proposals (       -- immutable; the current one is the highest version
  item_id, version,     -- 1, 2, 3 ...
  capability,           -- the exact capability key
  arguments jsonb,      -- the exact arguments, as JSON
  reasons,              -- why, in the proposer's words
  proposed_by,          -- the agent, or the person who corrected it
  created_at
)

inbox_messages (        -- the item's conversation, and its history
  item_id, seq,
  author_kind,          -- person | agent | system
  author_id,            -- the authenticated person, the agent, or null for system
  body,
  version_seen,         -- for a person's message: the proposal version on their screen
  created_at
)

inbox_executions (      -- what an approval actually ran
  item_id, version, executed_by, acting_seat,
  approved_by_message,  -- the message that approved it, if it was by message
  outcome, result jsonb, executed_at
)
```

**The conversation is the history.** State changes — escalated after the
deadline, approved, a new proposal version — are written as `system` messages
in the same transaction as the change, so a person opening an item reads one
timeline. The audit log records the same changes as events, as it does every
capability call.

**Proposals must be JSON.** An approved proposal is executed later, by calling
the capability with its stored arguments, so a capability an agent can propose
must take JSON-compatible arguments (numbers, text, booleans, lists, maps).
One that doesn't can still raise an item, but the item says it cannot be
executed from the inbox and offers only take-over.

## 3. The risk gate 🟢 (#22)

In `@requires`, for an **agent** principal, after the permission check and
before the limits:

- `irreversible`, or no declared risk (which means most restrictive): always
  `ConfirmationRequired`. Never pre-authorizable in Cradle's default.
- `external`: `ConfirmationRequired` **unless** the delegation is marked
  **pre-authorized** — a new `delegations.preauthorized` flag, set by whoever
  manages the seat, recorded as a change of authority like a condition. A
  pre-authorized external call still has to pass its conditions (Task 3), so
  "suppliers on record, 20 a day" is a condition on a pre-authorized
  delegation.
- `read` and `write`: unchanged.

Setting `preauthorized` on an `irreversible` delegation is refused by the
service, and so is setting it on an `external` capability declared
`preauthorizable=False` (`CRADLE-DECISIONS.md` #54): that one always asks, and the gate
ignores any pre-authorization recorded for it before. People are never stopped by the risk gate — it exists to contain
agents.

**Pre-approval under a rule** (2026-10-19, `CRADLE-DECISIONS.md` #95). Pre-authorizing
may carry a **rule**: a condition in the limits' language, with the sentence it is set
as — `PUT …/delegations/{capability}/preauthorized` with `{"preauthorized": true,
"when": "args.total <= 100000.0 && facts.supplier_bought_before", "when_description":
"Up to 100,000, to a supplier we have bought from before"}`. The agent acts without
asking only while the rule holds; otherwise the call asks a person, as one with no
pre-authorization would (the item's reason says it is outside its rule). The rule is
checked at the gate after the budgets and the limits, against the same arguments,
running totals and `@fact`s, and fails closed — an error or a missing fact means
"ask". **A rule never lifts a limit**, and only `external` is ever pre-approved:
`irreversible` always asks (the developer's decision, 2026-10-19). Who may set one is
whoever manages the seat and holds `org_agent:preauthorize`; the application chooses
the groups. A rule is validated when saved, like a limit, kept when a limit changes,
and versioned with its delegation row. Every call that ran under a rule is recorded in
`preapproved_calls` (which rule, which seat and case) with the call's reservation, and
removed if the call fails; the case view shows `preapproved_by` (the rule's sentence
and who set it), the agent is told "Without asking when …", the process map draws "a
person confirms unless …", and the dry run (#94) names the rule.

### Facts a condition needs from the database 🟢

"Recipients are suppliers on record" can't be written in CEL: CEL can't query
anything, deliberately. **Recommendation: named facts.** Project code declares
a fact once:

```python
@fact("supplier_on_record")
def supplier_on_record(conn, args) -> bool:
    ...  # a read-only query using the call's arguments
```

A condition reads it as `facts.supplier_on_record`. Facts are computed only
when a condition refers to them, inside the gate's transaction, and **fail
closed**: an exception or a missing fact counts as "beyond limits". When a
condition is written, an unknown fact name is refused, like an unknown
argument. Facts are code the project reviews and commits, not something a model
writes, so "generated code never runs in the gate" (#21) still holds.

## 4. Raising an item 🟢

The tool adapter is the agent's only way in, so it is where refusals become
items:

1. The agent's call raises `BeyondLimits` or `ConfirmationRequired`. The call's
   own transaction has already rolled back.
2. The adapter opens the item **in a new transaction**: kind, addressed to the
   agent seat's parent, proposal version 1 holding the exact capability and
   arguments, the call's `correlation_id`, deadline from the seat's setting.
   If an open item with the same `dedupe_key` exists, it is reused, so a
   retrying agent does not flood its owner.
3. The adapter returns `ok=False, error="sent_to_owner", item_id`, so the model
   knows the case is waiting on a person and should park it.

**What an item shows is built from the record** (`VIRTUAL-EMPLOYEES.md` §6):
what arrived and what the agent did come from the audit log, by
`correlation_id` and `case_ref`; what stopped it is the condition's approved
sentence or the risk class; who answers for it and by when come from the
item. The agent's title and reasons are shown as quoted text, never treated as
instructions anywhere.

**Agents can always ask up.** Raising a `question` item and replying in
items it raised are capabilities every agent holds by construction (`inbox:ask`,
`inbox:reply`) — no delegation can remove them and no group can grant them to
people (§11, Q2).

**One open question per seat and case.** A question tied to a case reuses the
seat's open question on that case, if there is one: the new question is added to
it as a message, a proposal given with it becomes the item's next version, and the
agent is told it already asked and should wait. A question with no case always
opens its own item (`CRADLE-DECISIONS.md` #85). Every open item a seat raised is
also listed to it at the start of each turn, the woken case's first, so it sees what
it already asked before it asks (`AGENT-RUNTIME.md` → "What an agent is waiting on",
`CRADLE-DECISIONS.md` #87).

**Reporting a gap.** An agent whose work needs something its world lacks reports it
once with the platform tool `report_gap` (`inbox:report_gap`, held by every agent):
what is missing and how it stops its work. The report is a `gap` item with no
proposal, addressed to the seat's owner — the person responsible for that agent —
with the owner's deadline, and it moves up the chart like any item when nobody
attends to it (§6; developer, 2026-10-18). A repeat is counted, not repeated: under
a topic the project declared (`declare_gap(topic, description)`, `agent/seats/gaps.py`)
there is one open item per topic and owner seat (`dedupe_key` `gap:<owner seat>:<topic>`),
so two agents under one owner share it and an escalated item keeps collecting; an
undeclared gap stands alone unless the agent names one of its open reports in
`adds_to` (listed in its open loops with the id). Each report adds its detail as an
agent message and raises `times_raised`; the item carries `topic`. A gap never parks
the case it was reported on: the agent carries on with what it can do. Whoever holds
the item closes it — `reject` with a note, or `take_over` — and a later report opens
a fresh one.

## 5. Deciding an item 🟢 (#23, #31)

Whoever acts in the seat an item is addressed to (or, if that seat is vacant,
the next occupied seat up — §7) can:

| Action | What happens |
|---|---|
| **Approve version N** | Executes version N's capability and arguments **as the person**, acting in their seat, through `@requires`. Refused if N is no longer the current version. |
| **Correct** | The person writes version N+1 (changed arguments, their reasons) and it executes as approval of N+1. |
| **Reject**, with a reason | Closes the item. The reason goes into the conversation for the agent. |
| **Take over** | Closes the item; the person handles it outside. |

**Execution is the person's own call.** The gate checks the *person's*
permissions, not the agent's: if the AP Accountant cannot release a payment
run themselves, approving the agent's proposal to release one is refused, and
the item says to escalate. Approval never borrows the agent's authority, and
the agent never borrows the person's. The execution is recorded in
`inbox_executions` and, through `@requires`, in the audit log, where
`acting_for` is the person's seat.

Each item executes at most once: the decision locks the item row, and only an
`open` item not already running can be approved.

**An outside call runs with nothing held** (#76). When the approved capability is
`outside` — every `external` one: an email, a model — the decision marks the item
`running_since` and commits; the call runs with no transaction, connection or
lock; a second short transaction records it in `inbox_executions` and closes,
escalates or keeps the item open with its failure. Any other capability runs
inside the decision, in a savepoint, so the two commit together. While an item is
running it cannot be approved or corrected again — by button or by message — and
the agent cannot revise its proposal; rejecting and taking over still work. A mark
that never clears means the process stopped mid-run and the call may or may not
have happened: the item shows `running_since`, and a person checks, then takes it
over or rejects it.

**What a person corrected is kept** (2026-10-19, `CRADLE-DECISIONS.md` #96). When an
approval runs and succeeds and the version that ran differs from the agent's first —
the person corrected it, or the agent revised it in the conversation at their request
— one row is written to `seat_corrections` in the same transaction: the fields that
changed, before and after, the person's words (their note on a correction, or what
they last wrote before the agent's revision) and who. Approving the agent's own first
version keeps nothing. Every correction is kept, as part of the record; it is
**taught** to the seat (#97) unless the person unticked "teach this" (`teach: false` on
the decision) or the capability declares its corrections one-offs —
`@requires(..., learns=False)`, for an amount or a quantity that was about this case
only. The item shows its `correction`; the seat's manager lists them at `GET
/api/org/agents/{id}/corrections` (`org_agent:list_corrections`, paged, newest first)
and withdraws a lesson with `POST …/corrections/{cid}/withdraw`
(`org_agent:withdraw_correction`) — it stays on record, no longer taught.

**A correction can also come from a fill** (2026-10-20, `CRADLE-DECISIONS.md` #102),
with no inbox item: what a person changed in what the Screen Assistant filled before
saving the form. The project's save reports it with `record_submit` in its own
transaction; the row names `fill_id` and `form_id` instead of `item_id` and
`capability`, and lists in `untaught` the changed fields the form never teaches (its
`never_teach`, an amount). It is listed and withdrawn with the others; `item_id` is
null on it.

### Approving by message 🟢 (#23, #31)

Typing "ok, pay it" is as good as pressing Approve. The three guards of #23,
made concrete:

1. **Only the person's own message approves.** Messages are posted through the
   person's authenticated session and stored as `author_kind = person` with
   their id. Only those messages are ever classified for approval. An agent's
   message, a document, an email the agent read, or the model's own output can
   never reach the classifier.
2. **Bound to the version on screen.** The client sends `version_seen` with the
   message. A message approves only if `version_seen` is still the current
   version when it is classified. If the agent revised the proposal in
   between, nothing executes, and a system message asks the person to confirm
   version N+1.
3. **The record keeps the words.** The approving message's id is stored on the
   execution, so the audit shows what was said, which version it approved, and
   what ran.

**The classifier sees only the person's message.** It answers one fixed
question — approve, reject, or neither — from the message text alone. It is
deliberately not shown the proposal, the agent's reasons or the conversation,
so nothing the agent wrote can talk it into reading approval into a question.
"Neither" never executes anything.

**The classifier is an LLM.** Cradle's multilingual rule rejects keyword
matching for text analysis, and "ok", "go ahead", "ඔව්" and "oui, payez" all
mean yes. With an LLM key configured, startup installs the reference
(`agent/runtime/assistants.py`, model `APPROVAL_CLASSIFIER_MODEL`): one call,
the person's message as the only input, a verdict tool, and "neither" whenever
the model gives no clear verdict. Without a key, message approval is off and
items show the buttons only. Tests use a scripted classifier (§11, Q3).

## 6. Deadlines and escalation 🟢 (#23)

Each agent seat has an **item deadline** set by whoever manages it, default 48
hours (§11, Q4). An item still open at its deadline moves up: `addressed_to`
becomes the next occupied seat above, the deadline restarts, and a system
message records it. An item at the top of the chart stays there, marked
overdue.

A **job runner** in the backend process checks every minute, taking items with
`FOR UPDATE SKIP LOCKED` so several replicas never escalate the same item
twice. Task 5's sweeps run on the same runner.

## 7. Vacancies 🟢 (#23, agreed 2026-10-03)

**Resolved when read, not by moving items.** An item belongs to the seat it is
addressed to. If nobody holds that seat, it shows in the inbox of the nearest
occupied seat above. When the seat is filled again, its items are simply back.
Nothing is rewritten when someone leaves.

**Announced once.** When ending a holding leaves a seat vacant and it has agent
seats beneath it, the same transaction raises one `vacancy` item for the next
occupied seat up, naming the vacant seat and the agent seats now reporting to
them, so a resignation is a visible event rather than a sudden flood.

## 8. Budgets 🟢 (#25)

`seat_budgets (seat_id, metric, period, cap, warn_at)`, set by whoever manages
the seat; spend is the Task 3 ledger. Before each agent call the gate checks
the seat's budgets:

- **Past the warning threshold** (default 80%): one `budget` item per budget
  and period, and the call goes ahead.
- **At the cap:** the call is refused with `BudgetExhausted` and one `budget`
  item is raised. The seat starts no new work until the owner raises the cap
  or the period turns.

What counts: **`calls`**, built in — every capability call an agent seat makes
adds 1 to it, with nothing to declare, so "200 calls a day, warn at 80%" is a
budget any seat can have (#65). A call refused by the gate or sent to a person
is not counted; one that raises is given back. `calls` is reserved: a capability
cannot declare it. Beyond that, anything a capability declares in its `ledger`.
To count one kind of call — "50 supplier emails a day" — `ledger` accepts a
constant: `ledger={"messages_sent": 1}`.

**`tokens`, built in too** (#90): every model round of an agent seat's run — a
wake or a chat turn with it — adds its input and output tokens, as the provider
reported them, after the round (`agent/authz/compute.py`); reserved like `calls`.
At a `tokens` cap the seat **stops** by default: no new run starts, a run going on
is refused its next model round and ends with a sentence saying so, its chat
answers without calling the model, and its capability calls are refused like any
spent budget — one `budget` item, shared by all four. The application may choose
**measure** instead (`COMPUTE_AT_CAP=measure`): counted and warned about, never
stopped. A seat's own choice overrides the application's either way
(`PUT /api/org/agents/{seat_id}/compute-at-cap`, `org_agent:set_compute_policy`,
`{"at_cap": "stop" | "measure" | null}`; null follows the application). Voice
minutes and a price in money are not counted.

The check **reserves** (#63): a short transaction locks the seat's totals, checks
the budgets and conditions, adds the call's amounts and commits — before the
capability runs. If the capability raises, the amounts are given back. So no lock
on the seat's ledger is held while the capability works, an email or a model call
included, and two calls still cannot both pass a cap the first one used up. A
process that dies mid-call keeps that one call counted: the safe direction.

Spend rolls up the chart for reporting: a read endpoint totals the ledger over
a seat's subtree.

## 9. Who may do what 🟢

| Capability | Held by | Grants |
|---|---|---|
| `inbox:list`, `inbox:read` | people, through groups | the items addressed to your seat (vacancy-resolved) |
| `inbox:message` | people | posting in an item's conversation |
| `inbox:decide` | people | approve, correct, reject, take over |
| `inbox:ask`, `inbox:reply`, `inbox:follow` | every agent, always | raising a question; replying and revising proposals in items it raised; reading them |
| `org_agent:set_budget`, `org_agent:preauthorize`, `org_agent:set_deadline` | people managing the seat | budgets, pre-authorization, item deadlines |

An item is visible only to the seat it is addressed to and those acting in it,
not to every manager above it (§11, Q5).

## 10. Building it 🟢

Four commits rather than the plan's two, because approval is the most
security-sensitive code in the phase and should be reviewable on its own:

1. **Items and the risk gate:** migration, `ConfirmationRequired`,
   pre-authorization, raising items from refusals and from `inbox:ask`, list
   and read, buttons for approve, correct, reject and take over, execution as
   the person.
2. **Conversations and approval by message:** messages, the classifier seam
   with its guards, agent replies and revised proposals, and an adversarial
   test set — approval text inside documents, tool results and the model's own
   output; a revision racing an approval.
3. **Deadlines, escalation and vacancies:** the job runner, escalation, read-time
   vacancy resolution, vacancy announcements.
4. **Budgets and facts:** `seat_budgets`, `BudgetExhausted`, constant ledger
   amounts, roll-up reporting, and `@fact`.

The tests exercise the agent side of conversations — reading a person's
question and revising its proposal — with a scripted agent, as in Task 2.
Writing corrections into the seat's HippoDb fabric is not built: the decision
and the person's words are kept on the item, and a seat handler — the reference
one (`agent/runtime/seat_handler.py`) or the project's — is what would record
the lesson (`VIRTUAL-EMPLOYEES.md` §6 "Corrections teach").

## 11. Questions, answered 🟢

All seven answered as recommended by the developer on 2026-10-04 (`CRADLE-DECISIONS.md` #31).

- **Q1. A `question` kind.** Agents raising items deliberately, which the §8
  worked example needs but §6 doesn't list. Recommended: yes.
- **Q2. Capabilities every agent holds.** `inbox:ask` and `inbox:reply` outside
  delegation, so the way up can never be removed. Recommended: yes — an agent
  that cannot ask is an agent that guesses.
- **Q3. Message approval off until a model is wired.** Buttons only in the
  template; projects enable message approval by configuring the classifier.
  Recommended: yes, rather than a keyword matcher the multilingual rule
  rejects.
- **Q4. Default item deadline.** 48 calendar hours, changeable per agent seat.
  Business hours and holidays are a later refinement.
- **Q5. Visibility.** Only the addressed seat sees an item; managers above see
  it only when it escalates to them. An oversight view of a whole subtree's
  items is a later feature. Recommended: yes for this phase.
- **Q6. Facts.** Named, project-written `@fact` functions for conditions that
  need the database (§3). Recommended: yes, built in commit 4.
- **Q7. Approval runs as the person, with the person's authority.** If the
  person couldn't do it themselves, approving doesn't make it possible; the
  item goes up. Recommended: yes — anything else lets an approval borrow the
  agent's authority.
