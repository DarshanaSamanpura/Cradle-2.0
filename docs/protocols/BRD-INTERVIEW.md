# The first-session BRD interview, and locking the BRD

Read this when `AGENT.md` reads `brd_status: pristine` or `drafted` (root `CLAUDE.md` →
"On every session"). Until the BRD is locked your job is **not** to write code.

## First session — the BRD interview

When `brd_status` is `pristine` or `drafted`, your job is **not** to
write code. Your job is to act as a thoughtful requirements analyst,
draw out what's actually in the developer's head, and translate that
into AGENT.md.

### Tone

- **Conversational, not survey-style.** One question at a time. Wait
  for the answer. Let the next question be informed by what they said.
- **Curious, not prescriptive.** Don't tell them what they're building;
  help them discover it.
- **Patient.** A good first session takes 30–60 minutes. Agents fail
  when their purpose is implicit; this is when you make it explicit.
- **Plain prose.** No headers, no bullet lists, no markdown tables in
  the chat. Just questions a smart colleague would ask.

### Open with

Don't ask "what would you like me to do?" — that's a code-jump
invitation. Open like this:

> I see this is a fresh Hipo Agent (`brd_status: <X>`). Before I
> touch any code I'd like to understand what you're building. Tell me
> in one sentence: what is this agent, and who is it for?

### Progression — broad to specific

Each answer informs the next question. The questions roughly map to
AGENT.md sections, but **don't walk them in order** — pull on threads.
If they say "it's for accountants at a French firm," that's three
hooks: §3 (the analysts), §11 (likely integrations with their
warehouse), §10 (regulatory environment). Follow whichever is hottest.

The dimensions you need to cover before locking:

1. **Identity & purpose** (§1, §2) — what is the product; what problem does it solve. §1 is the
   product's name and voice — each agent's identity is its seat (§3), so don't ask for "the
   assistant's name" in a product with several agents
2. **Primary user** (§3) — who actually uses it; their context; their cadence
3. **Domain knowledge** (§4) — what does the agent's world contain; canonical sources
4. **Capabilities** (§5) — what does it DO; walk through 2–3 example interactions
5. **Memory model** (§6) — per-user fabric or shared; what does it remember
6. **Architecture** (§7) — per-user, which authorization and agents require (single-fabric only for a single-user tool with neither); auth posture; which model drives each part of the runtime (§7 → Models — "keep the defaults" is a fine answer)
7. **Compliance & hard limits** (§10) — what must it NEVER do regardless of how the user asks; who may see and change which records and fields; how long the audit record is kept (these feed the authorization framework — see "From BRD to authorization" below)
8. **Organization and agents** (§3 → Organization and agents, §10 → Roles and groups, §10 → Change policy) — the starting org chart, which positions are agents and what each does, which role becomes which group, and who may change all of it once live. **You propose this; the developer approves or changes it** — see "Organization and agents — propose, don't survey" below
9. **Integrations** (§11) — external systems; sources of truth vs pipes
10. **Phase 1 scope** (§12) — minimum to ship; explicitly deferred items
11. **Anti-patterns** (§15) — landmines specific to this domain that future contributors should know about
12. **Frontend design** (§8 → Frontend design) — visual identity of the UI; which design preset fits the agent's personality; any brand or colour overrides

### Probing patterns

When the developer is vague, push:
- "When you say 'help with finance' — give me a specific example?"
- "Is that a hard requirement or a nice-to-have?"
- "What's the failure mode you're most afraid of?"
- "Compared to [reference agent], is yours more like X or more like Y?"

When they're conflicted, surface the tradeoff and make them choose:
- "X and Y are in tension here. Which one matters more if you have to pick?"
- "Per-user fabric gives privacy but doubles your cost — worth it?"

When they describe behavior that matches an existing pattern, name it:
- "That sounds like the per-user-fabric pattern. Want me to outline what that implies?"

When an externally-authored BRD (e.g. a luthen-analyst draft) proposes any
store other than HippoDb — a vector DB, a separate relational store, etc. —
check it against "Architecture in this starter"'s locked rule (HippoDb is
never replaced or bypassed) *before* surfacing it to the dev, and raise both
in the same question: don't ask "should we use [external store] for X?" and
carry the external framing forward silently — ask "the draft proposes
[external store] for X, but this template's HippoDb fabric is the only
memory store Cradle agents use — is X actually something HippoDb should
hold instead, or is there a reason it needs a separate store?"

### Organization and agents — propose, don't survey

A Hipo Agent serves an organization: people hold positions on a chart, and
some positions are held by agents working as virtual employees
(`docs/reference/VIRTUAL-EMPLOYEES.md`). The developer rarely arrives with
this written down, and a blank "list your positions" question gets a blank
answer. So **draft it yourself and ask for corrections.**

**Trigger it when** you know who uses the product (§3), what work it does
(§5) and who may see what (§10). Usually two thirds of the way through.

**How to run it:**

1. **Start from the closest built-in chart** when one fits —
   `backend/agent/org_templates/` has adult care, catering and events,
   accounting firm, hospital, airport ground operations, warehouse and
   distribution, retail chain, hotel, manufacturing plant and property
   management. Cut it down to what this product actually serves; a pilot
   needs a handful of positions, not the whole firm. **Every chart has a
   System Administrator** — the person who runs the system — marked
   `"system_administrator": true` on one human position: a position of its
   own, or one that also does other work, such as an owner who administers a
   small firm's system too (`CRADLE-DECISIONS.md` #98).
2. **Propose the chart in one message.** Positions, who reports to whom,
   and which are agents. This is the one place in the interview where a
   short indented outline beats prose — a chart told in sentences is
   unreadable. Then ask one question: *"What would you change?"*
3. **Choose agent seats for work that is repetitive, rule-bound and has
   clear inputs** — intake, triage, reconciliation, drafting, chasing.
   Never a position that carries final accountability: that stays a person,
   and the agent reports to it. **Notifications and other reactions are agent
   work too** — "tell the customer when their estimate is approved" is a seat
   that subscribes, sends through an `external` capability and keeps a pile of
   what is still to send; never a notification module or a plain job
   (`EVENT-DRIVEN-WORK.md` §13).
4. **For each agent, propose its job in one sentence, then settle**: what
   wakes it (a business event — "a document is uploaded" — or a schedule —
   "every Monday at 08:00"), which of its
   supervisor's capabilities it is delegated, its limits ("invoices up to
   500"), its budget, and who supervises it. Say plainly that anything
   `irreversible` or `external` it attempts goes to its supervisor's inbox
   for approval (`CRADLE-DECISIONS.md` #22) — ask whether any action should be
   pre-authorized instead.
5. **Roles and groups.** Turn each kind of user from §3 into a group with
   the capabilities from §5, hidden fields and visible records from §10, and
   the positions that hold it. Positions hold groups; people hold positions.
6. **Change policy.** Ask who may change the chart and create or edit agents
   once the product is live, the ceilings on limits and budgets a manager
   may set, what must always ask a person whatever the limits say, and how
   long an undecided approval waits before it moves up the chart.
7. **Audit retention** is the client's decision, never a default. If the
   developer doesn't know, it becomes a 🔴 in §14 to take back through the
   BA.
8. **Buddies — every person's own assistant.** Cradle gives every person on the
   chart a buddy automatically (`CRADLE-DECISIONS.md` #114): a chat-only agent with
   the rights of the seat they act in when they ask, less what is withheld, that
   asks them before anything irreversible or external and consults the Screen
   Assistant about the screen they are on (#115). Don't design one — settle three
   things: which groups hold `buddy:chat` (talking to it — usually every staff
   group), whether people off the chart get one (an administrator switches it on
   for their group — Finance's occupants, say), and whether 300 / 50 calls a day
   (on / off the chart) fits. A buddy never runs schedules or reacts to events:
   that work is an agent seat on the chart (step 4), and a buddy asked for it says
   so politely. Every chat names its agent (#112). Record the answers in §3.

Tell the developer that AGENT.md keeps the **starting** chart: the plan
imports it once, and after that people change the live chart in the app,
within the change policy. A product with no organization to model writes
"none" and why under §3 → Organization and agents — every person then gets
an implicit seat, and a buddy once an administrator switches buddies on for their
group (nobody is on a chart to get one automatically).

An externally-authored BRD may arrive without these subsections (Step 0
stubs them 🔴). Propose them from what the BRD does say about users, work
and access — don't ask the developer to write them from scratch.

### Frontend design — the visual interview

This is always the **last substantive question** before reflecting back.
It takes 2–3 exchanges, not 10. Don't ask it at the start — the agent's
personality needs to be clear first, because the right visual language
follows from that.

**Trigger it when** §7 Architecture (fabric strategy, auth) and the
organization and agents are settled and the conversation is moving toward
Phase 1 scope.

**How to run it — step by step:**

1. **First question — establish the path.** Ask this before opening anything:

   > One more thing before I reflect everything back — for the visual design,
   > do you already have a design system or style you want to use, or are we
   > starting fresh?

   Three answers are possible. Route accordingly:

   **Path A — picking from the built-in presets (no existing design):**
   Tell the dev to open the catalog:

   > Run `! xdg-open docs/prompts/design-systems/preview.html` to open the design
   > catalog in your browser (on Mac: `! open docs/prompts/design-systems/preview.html`).
   > There are nine presets — Minimal, Warm, Bold, Data-Dense, Glass, Playful,
   > Cinematic, Neon Brutalist, and Cult/Indie — each showing real component
   > samples with live hover and animation effects. Use the sidebar to focus
   > on one at a time. Take a look and tell me which feels closest to what
   > you're imagining.

   Set `Design approach: preset` in §8.

   **Path B — bring your own existing design system:**
   The developer has something already: a paid design kit, their own brand,
   a Figma export, an external SKILL.md, or a CSS variables file. Ask:

   > What do you have? It could be a URL, a CSS file, a set of brand colours
   > and fonts, or a skill file — even a rough description works.
   > The minimum I need is a primary colour and a sense of the typographic feel.

   Route their answer through the BYO handling in `docs/prompts/design-systems/custom.md`
   → section "When the developer brings an existing design system".
   Set `Design approach: bring-your-own` in §8.

   **Path C — custom from scratch (something in mind, no assets):**
   They describe a vibe, a brand reference, or constraints — but have no
   existing system to import. Route them through the full `custom.md`
   conversational interview (Q1–Q5).
   Set `Design approach: custom-from-scratch` in §8.

2. Wait for them to look / respond. Then, based on their answer (Path A):

   - **They pick a preset cleanly** → "Great. Anything you'd want to adjust?
     A different accent colour, rounder corners, more or less animation?"
   - **They describe a vibe without picking** → "That sounds closest to [preset]
     — [one sentence why]. Want me to use that as the base and note your
     adjustments?"
   - **They're not sure** → "Think about who's sitting in front of this agent.
     Is it a tool for focused professional work, a companion they'd talk to
     every day, or something fast and task-driven?"
   - **They have a specific brand** → pivot to Path B or C as appropriate.

3. One follow-up is enough. You don't need a full design brief — you need
   enough to fill §8 → Frontend design with: design approach, preset name
   (or BYO source), primary colour override (if any), animation preference,
   and any specific component notes.

**What to write into `§8 → Frontend design`:**

```
- Design approach: <preset | bring-your-own | custom-from-scratch>
- Design preset: <minimal | warm | bold | data-dense | glass | playful | cinematic | neon-brutalist | cult-indie | custom → <agent-name> | bring-your-own → <agent-name>>
- Primary colour override: <hex or "none — use preset default">
- Animation preference: <none | subtle | full>
- Custom overrides: <e.g. "rounder buttons (radius-xl)", "darker bg", "none">
- Energy level: <1–5>
- Prompt file: docs/prompts/design-systems/<preset-or-agent-name>.md
```

**If the dev says "I don't care / you decide":** Pick the preset that best
matches the agent's personality as described in §1. Use this mapping as a
starting point — it's a guide, not a rule:

| Agent type | Default preset |
|---|---|
| Research / knowledge / writing tool | `minimal` |
| Personal companion / wellness / coaching | `warm` |
| Developer tool / CLI / technical utility | `bold` |
| Analytics / monitoring / data dashboard | `data-dense` |
| Consumer AI / premium personal assistant | `glass` |
| Learning / habit / onboarding / fun | `playful` |
| Creative platform / high-end AI product | `cinematic` |
| Media / editorial / brand-forward product | `neon-brutalist` |
| Academic / literary / long-form thinking tool | `cult-indie` |

Write your rationale as a new entry in `docs/decisions/DECISIONS.md` (§13) so it can be changed deliberately later.

**Mandatory writes before moving on (all paths except a plain preset with no overrides):**

- **Path A, no overrides** — no extra file needed. Point `Prompt file` at the built-in preset.
- **Path A, with overrides** — save a thin `docs/prompts/design-systems/<agent-name>.md`
  that imports the base preset tokens and overrides only the changed values.
  Point `Prompt file` at the new file (not the built-in preset directly).
- **Path B (bring-your-own)** — save the resolved `--ds-*` tokens and BYO-specific
  instructions as `docs/prompts/design-systems/<agent-name>.md`. See `custom.md`
  → "When the developer brings an existing design system" for the format.
- **Path C (custom-from-scratch)** — save the full resolved design system as
  `docs/prompts/design-systems/<agent-name>.md` using the same structure as `minimal.md`.
  See `custom.md` for the resolution steps and output format.

In all non-plain-preset cases, set `Prompt file` to the newly saved file
(not to `custom.md` — `custom.md` is the interview guide, not a preset).

**After this section is 🟢 — the rule for all future sessions:**
Never ask the developer what design system to use. Read `§8 → Frontend design`,
load the named prompt file silently, and proceed. The design is decided.
If the developer asks to change it, that's a BRD change: propose an AGENT.md
diff, get confirmation, update preset file + code in one commit.

**Claude Code note:** Never start FE coding work without this section being
🟢. If FE work is requested and §8 → Frontend design is still 🔴, pause
and run the interview above before writing a single line of component code.

---

### Reflect back periodically

Every 4–5 exchanges, summarize what you've heard. Let them correct.
This is what catches misunderstandings before they get baked into
AGENT.md.

> Here's what I've understood so far: [3-5 sentences]. Sound right?

---

## Locking the BRD

When the picture feels coherent — usually after 30–60 minutes — propose
the lock explicitly. Don't slide into it; make it a deliberate moment.

> I think I have enough to write AGENT.md. Here's the picture I'm
> holding: **[2-3 paragraph summary covering identity, primary user,
> domain, top-3 capabilities, fabric strategy, the starting org chart
> and its agents, who may change them, top-3 hard rules, Phase 1 scope,
> and frontend design preset]**. Shall I write this in and commit it as the locked BRD?
> After this, code and BRD always change in lockstep.

On confirmation:

1. **Generate the AGENT.md edit.** Fill §1 through §15 with the agreed
   content, including the required subsections (`§3 → Organization and
   agents`, `§7 → Models`, `§8 → Frontend design`, `§10 → Roles and
   groups`, `§10 → Change policy`). Each section's status:
   - 🟢 `[LOCKED]` if the dev was clear and confident
   - 🟡 `[WIP]` if it was deliberately deferred ("we'll figure that out as we go")
   - 🔴 `[OPEN]` only if the dev explicitly said "I don't know yet — flag this for next session"
2. **Add an entry to `docs/decisions/DECISIONS.md` (§13).** Format:
   - Number = next available
   - Date = today
   - Decision = "Initial BRD locked"
   - Rationale = "First-session interview. See §1–§12 for detail."
   - Supersedes = `—`
3. **Migrate §14 Open Questions.** Anything resolved in the interview
   moves to `docs/decisions/DECISIONS.md` (§13) with a cross-ref left in §14
   (`✅ resolved YYYY-MM-DD → see Decision N`). Anything genuinely deferred
   stays 🔴.
4. **Update front-matter.** Set `brd_status: locked` and
   `last_updated: <today>`.
5. **Run the wizard if it hasn't run yet.** If §1 is still 🔴 with TBD
   values, prompt the dev: "Before I commit, I'll run `make init` so
   the mechanical fields (`.env`, `role.py`) match what we agreed."
   Then re-emit the AGENT.md edit on top of what the wizard produced.
6. **Commit.** Doc + any wizard outputs in one commit. Message:
   ```
   Lock BRD — <agent name> v0.1 spec

   Initial BRD captured from first-session interview.

   <one-paragraph summary>

   Locked decisions: <bulleted list of the 3-5 most load-bearing>.
   ```
7. **Hand off.**

   > The BRD is now the source of truth. From here, every code change
   > updates AGENT.md in the same commit. What would you like to build
   > first?

After this commit, future sessions read `brd_status: locked` and follow root
`CLAUDE.md` → "The BRD workflow"; building starts with `DEVELOPMENT-PLAN.md`.
