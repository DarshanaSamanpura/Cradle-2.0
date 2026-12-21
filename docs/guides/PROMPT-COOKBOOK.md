# PROMPT-COOKBOOK.md — Claude Code prompts that work well in Cradle

Tested patterns for driving development sessions. Copy-paste, adapt the
specifics to your agent. Each recipe assumes the BRD workflow from
`CLAUDE.md` is in effect (update `AGENT.md` first, then code, in the
same commit).

---

## Starting a fresh session

> **Walk me through `AGENT.md`. For every 🔴 Open Question, ask me about
> it in priority order. Don't write any code yet — I want to align on
> the doc first.**

Use this on day one. Claude reads the BRD, opens conversation around
each unanswered section, and migrates resolved questions to
`docs/decisions/DECISIONS.md` (§13) as decisions.

---

## Adding a feature (the canonical loop)

> **I want to add `<capability>`. Walk me through the change:
> 1. Which AGENT.md section(s) does this affect?
> 2. Show me the proposed doc diff.
> 3. After I confirm, plan the code change (files + tests).
> 4. Implement, run `make test`, and commit doc + code together.**

The "step 1 and 2 before any code" framing is what keeps the BRD
load-bearing. Without it, Claude tends to jump to code and document
later (or never).

---

## Adding a tool

> **Add a tool `<name>` that does `<purpose>`. It should be `<tier:
> always-on | scope-gated | escape-hatch>`. Trigger phrase: *"<sample
> user request>"*. External dep: `<API or DB>`.
>
> Add a row to AGENT.md §5 first, then implement in
> `backend/agent/toolkits/<domain>.py`, registered via `backend/agent/tools.py`'s
> `register_tool` (see `backend/CLAUDE.md` → Tool decomposition), and add tests.
> Run `make test`. Commit.**

If the tool needs a new integration, drop a §11 row in the same diff.

---

## Authoring the Phase 1 seed (the big one)

The seed is the agent's initial brain. See [`SEED-AUTHORING.md`](./SEED-AUTHORING.md)
for the full six-phase walkthrough. The cookbook prompts below correspond
to the three gating moments in that workflow.

### Phase 1 — propose ontology only

> **For my domain `<X>`, propose ontology first — the concept TYPES,
> not instances. Don't write code. List 4–10 type names with one-line
> descriptions. I'll review the list before we move to Phase 2.**

The point of this gate is to prevent a flat soup of unrelated concepts.

### Phase 2 — propose instances of each type

> **Now propose 5–10 instances per type. Show me the table:
> `label | type | tags | description | source`. No code yet — I'll
> review the table before we commit anything.**

### Phase 2/3 — write the seed files and tests

> **Add those concepts to `backend/agent/seed/concepts.py`. Add bridges
> linking the most-actionable concepts to their tools (start at
> `weight=0.7`). If we have any hard rules, add them to `rules.py` with
> `source` and `confidence`. Update AGENT.md §4 to describe the
> ontology and exclusions. Add the four seed-completeness tests from
> `docs/guides/SEED-AUTHORING.md` Phase 6. Commit doc + code together.**

### Iterating the seed later

> **The agent didn't recognize `<X>` in conversation just now. Either
> it's missing from the seed, or it's there but the bridge weight is
> too low. Diagnose, then propose the fix.**

---

## Auditing drift between code and BRD

> **Audit drift: does the code in `backend/agent/` still match
> `AGENT.md`? List specific divergences as `(file:line) — (AGENT.md
> §X) — (what's wrong)`.**

Run this periodically, especially before a release. The BRD is only as
load-bearing as the audits keeping it honest.

---

## Promoting single-fabric → per-user

> **Promote my agent from single-fabric to per-user. Show me the
> diff plan first:
> 1. AGENT.md §7 fabric_strategy and a docs/decisions/DECISIONS.md (§13) entry
> 2. backend/.env FABRIC_STRATEGY change
> 3. Any role.py or seed changes implied
> 4. Frontend impact (login/register surface lights up automatically — confirm)
> 5. Test impact**

The wizard supports re-running but won't toggle this for you in-place
without confirmation. This prompt forces the explicit conversation.

---

## Wiring the real LLM (replacing EchoHandler)

> **I'm ready to use the real model. Fill AGENT.md §7 → Models with me, set
> the provider key and model settings in `backend/.env`, and check the
> reference runtime picks them up: a chat turn and an agent seat acting on a
> subscribed event. Don't rewrite `backend/agent/runtime/` unless §7 records
> a reason to.**

Cradle's reference runtime (`docs/reference/AGENT-RUNTIME.md`) is the wiring;
EchoHandler only answers while no provider key is set.

---

## Adding a new endpoint

> **Add `<METHOD> /api/<path>` that does `<purpose>`. Per-user only?
> `<Y/N>`. Update AGENT.md §8 first, add the route as a top-level handler in
> `backend/agent/routes/<domain>_routes.py` (a module-level `router`, included at
> startup — never edit `backend/agent/server.py`; see `backend/CLAUDE.md` → Folder structure),
> write contract tests in `backend/tests/test_server.py`, and (if it'll be
> called from the UI) add a typed wrapper to `frontend/src/lib/api.ts` with
> vitest coverage.**

---

## Adding a background job

> **I want a job that runs every `<interval>` and does `<X>`.
> Update AGENT.md §6 (Memory model — jobs section), wire it through
> the SDK's MemoryJobsConfig (using `MEMORY_JOBS__<NAME>=true` in
> `.env`), and add a test that asserts the job's enable flag is
> respected.**

Don't reinvent scheduling — Cradle agents use the SDK's scheduler
which already handles enable/disable per job.

---

## Debugging "the agent doesn't know X"

> **My agent didn't know about `<X>` during chat. Two possibilities:
> 1. `<X>` isn't in the seed — check `backend/agent/seed/concepts.py`
>    and the loaded fabric (`agent_network.* tables` aren't a thing
>    in Cradle, but you can probe HippoDb directly).
> 2. `<X>` is in seed but didn't surface — the THINK step missed it.
>    Inspect the matched concepts at debug log level.
>
> Diagnose which one, then propose a fix.**

---

## Adding a new compliance rule

> **Add a hard gate: the agent must never `<X>`. Update AGENT.md §10.
> If a person may still do `<X>` with approval, declare its capability
> `irreversible` or `external` so an agent's call goes to its supervisor's
> inbox; if it must never happen at all, grant its capability to no group
> (or don't build it). Add tests covering both the allowed and the blocked path,
> and an entry to AGENT.md §15 (anti-patterns) so future contributors
> won't undo it.**

Hard gates belong in code AND docs. Code-only gates rot when someone
refactors and "didn't know"; doc-only gates aren't enforced. The code is
the authorization framework, never a second check in a route or tool
(`CLAUDE.md` → "Authorization").

---

## Reviewing a PR / staged change

> **Review the staged diff:
> - Does AGENT.md change in lockstep with the code?
> - Are there entries in `docs/decisions/DECISIONS.md` (§13) for any locked decisions?
> - Are §14 questions migrated correctly (resolved → `docs/decisions/DECISIONS.md`,
>   original line preserved with the cross-ref)?
> - Does coverage stay ≥80% on `backend/agent/`?
> - Any new anti-patterns worth recording in §15?**

---

## When stuck — escalation prompt

> **I'm stuck on `<problem>`. Before suggesting a fix, do this:
> 1. Re-read the relevant AGENT.md section.
> 2. Suggest 2–3 options with tradeoffs — lead with the
>    conservative one (delegating shims, no API changes).**

Conservative-first is the locked rule from `CLAUDE.md`. This prompt
makes it explicit when you specifically want options laid out.

---

## Style notes for these prompts

- **Specific > generic.** "Add a tool that calls Stripe" beats "Add a
  payment tool."
- **Lead with the BRD section.** Most prompts above name the
  AGENT.md sections affected. That focuses Claude on the workflow.
- **Cap output when you don't need depth.** "Under 200 words" or
  "respond with the diff plan only" works when you want a planning
  pass rather than implementation.
- **Don't paste the whole AGENT.md back at it.** Claude already has
  it loaded. Just reference sections by number.
