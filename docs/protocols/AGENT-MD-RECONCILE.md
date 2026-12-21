# Reconciling an `AGENT.md` that fails the structural check

Read this when `make audit-agent-md` (Step 0 of root `CLAUDE.md`) reports gaps. It happens
once per project, when `AGENT.md` was replaced by an externally-authored file — most
often a luthen-analyst draft handed off through luthen-hq — or when a newer Cradle
template added a section after the BRD locked.

**If it reports gaps, first check whether this project's front-matter
already reads `brd_status: locked` — read that line directly, even though
the script reported gaps.** If it does, **stop and ask the developer
before continuing**, rather than applying the reconciliation steps below.
A locked project reporting gaps almost always means the *template* moved
on (a newer Cradle release added a section or front-matter key) after
this project locked its BRD, not that `AGENT.md` is an unreconciled
externally-authored hand-off — those two situations look identical to the
script but call for opposite responses. Forcing `drafted` on an
already-locked project would wrongly reopen the interview, and if a
Client Request is in flight, could sweep it into the CR intake's
`pristine`/`drafted` absorb path (`CLIENT-REQUEST-INTAKE.md` → procedure
step 3) — **a CR must never ride a demotion to `drafted` into the
interview/absorb path.** Only fall through to the steps below when
`brd_status` is missing entirely, or already reads `pristine`/`drafted`.

**Otherwise, reconcile before reading `brd_status` at all** (the
incoming file's front-matter may be incomplete or absent, so `brd_status`
itself may not be readable yet):

1. **Inject missing front-matter keys mechanically — don't ask the dev.**
   These are Cradle-only bookkeeping fields the client's world doesn't
   know about: `agent_hostname` (derive per `backend/scripts/init.py`'s
   `derive_hostname` — it already falls back to `misc` when a domain
   isn't known yet, so don't block on this), `cradle_version` (read the
   top version heading in *this project's own* `CHANGELOG.md` — not
   whatever the latest upstream Cradle template happens to be, since this
   checkout may predate it), `phase: 1`, `last_updated` (today). Drop a
   `networked` key if the file has one — the template retired it.
2. **Force `brd_status: drafted` unconditionally** — even if the incoming
   file sets `locked`. Never trust an externally-set `locked`; it would
   skip the interview (`BRD-INTERVIEW.md`) entirely, and this file was never through
   Cradle's own locking process.
3. **Stub out missing sections and required subsections** — title plus
   `**Status:** 🔴 [OPEN]` only, no invented content. The script names
   each missing subsection (`§3 → Organization and agents`, `§7 → Models`,
   `§8 → Frontend design`, `§10 → Roles and groups`, `§10 → Change
   policy`); add it under its section. If a section is present but thin,
   leave it alone; the interview handles that.
4. **Fall through to the `drafted` row** of root `CLAUDE.md`'s `brd_status` table. The first-session
   interview naturally interrogates every newly-stubbed 🔴 section
   alongside anything luthen-analyst supplied but left thin.

This reconciliation is a one-time thing per project — once step 1–3 are
applied, `make audit-agent-md` reports conformant on every later session,
so this section stays a no-op from then on. It never repeats for the
same project.

**Maintaining the template itself:** if you ever change `AGENT.md`'s own
skeleton in the Cradle repo (add, rename, or remove a section or a
front-matter key), update `docs/templates/agent-md-template.md` to match
in the same commit. The script only catches a project's `AGENT.md`
drifting from the template — it has no way to notice the template itself
going stale.
