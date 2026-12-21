# Upgrading a project through a Cradle patch release

For a **patch** bump only — `v1.1.1` -> `v1.1.2`, the same `MAJOR.MINOR`,
just the trailing number changing. For a minor or major jump (`v1.1.x` ->
`v1.2.0`, or any `vX.y.z` -> `v(X+1).0.0`), use
[`UPGRADING-CRADLE.md`](UPGRADING-CRADLE.md) instead — that's deliberate,
prose-driven reconciliation with Claude Code, because those jumps can
introduce things a project may have since diverged around (a new
transport, a new required section). A patch is different by definition:
Cradle promises a tagged patch release never touches anything
project-owned (`AGENT.md`, `docs/decisions/DECISIONS.md`,
`DEVELOPMENT_PLAN.md`, `docs/plans/`, `backend/.env`; Cradle's own
`AGENT.md` changes only its `cradle_version:` stamp, which the script writes
into yours) — only its own
infrastructure (`backend/scripts/`, `docs/protocols/`, `Makefile`,
`CLAUDE.md`, reference frontend/backend code, and so on). That guarantee
is what makes a much more mechanical upgrade path safe.

## What you'll be given

One file: `cradle-patch-vX.Y.Z-to-vX.Y.W.py`. Nothing else — no
accompanying data files, no need for a Cradle checkout, no network access
to anywhere Cradle is hosted. Every changed file's before/after content is
embedded directly in that one script's own source.

## Step 1 — check your current version

Open `AGENT.md`'s front-matter and find `cradle_version:`. The patch
script only applies to a project starting at *exactly* that version —
running it from the wrong starting point refuses immediately rather than
guessing.

If you need to jump more than one patch (`v1.1.1` -> `v1.1.5`), ask
whoever cuts Cradle releases for a script generated directly for that gap
— it's a single command on their end (`make cut-patch FROM=v1.1.1
TO=v1.1.5`), not something you chain yourself.

## Step 2 — run it

From your project root:

```bash
python cradle-patch-vX.Y.Z-to-vX.Y.W.py
```

(Or whichever `python`/`python3` resolves to a Python 3 interpreter — the
script is standard-library only, it doesn't need your project's own
`.venv`.)

## Step 3 — read the report

Every touched file lands in one of four buckets, printed as it goes:

- **`✓ merged cleanly`** — Cradle's change applied with no overlap with
  anything you'd changed in that file. Nothing to do.
- **`+ added`** — a new file Cradle introduced. Written straight in.
- **`- removed`** — a file Cradle deleted upstream, and your copy hadn't
  diverged from what it replaced, so it was safe to remove here too.
- **`✗ CONFLICT`** — you'd modified the *same region* of a file Cradle's
  patch also touched. The file now has standard `<<<<<<<` / `=======` /
  `>>>>>>>` markers, exactly like any other git merge conflict — resolve
  them the same way you always do, keeping whichever side (or a
  combination) makes sense for your project.
- **`⚠ skipped`** — something needed a human call: Cradle wanted to add a
  file at a path you already have something else at, or wanted to remove
  a file your project has since modified. The reason is printed; review
  and decide by hand.

`AGENT.md`'s `cradle_version` is bumped to the new version regardless of
whether anything conflicted — the attempt genuinely happened, and a
partially-resolved patch is still meaningful progress, not something to
silently discard.

## Step 4 — resolve, review, commit

1. If anything shows `✗ CONFLICT`, open each file and resolve the markers
   — same muscle memory as resolving a `git merge` conflict.
2. If anything shows `⚠ skipped`, read the reason and decide by hand
   whether to apply it yourself, or leave it.
3. Run `git diff` and read through everything that changed, the same way
   you'd review any other patch before committing it.
4. Run `make test` (and `make audit` / `make audit-agent-md` if you touch
   anything those check) to confirm nothing broke.
5. Commit. Nothing was staged or committed automatically — this is a
   normal, reviewable diff in your working tree, not a silent apply.
6. Delete the patch script — it's inert once used, but no harm in
   deleting it for tidiness.

## Why this is safe even for files you've customized

The merge isn't a blind overwrite. Every changed file is 3-way merged
(via `git merge-file`) against exactly what Cradle's patch changed and
exactly what you have now — if your changes and Cradle's changes don't
overlap, both apply together automatically; if they do overlap, you get a
real conflict to resolve, never a silent loss of your own work. This is
the same reason a reference file like `frontend/src/pages/Chat.tsx` can
get a genuine Cradle bug fix delivered through this mechanism even though
it's exactly the kind of file most projects have since extended.

## For Cradle maintainers — cutting a patch release

See `cut_patch_release.py`'s own module docstring, and
`docs/guides/RELEASING-CRADLE.md` for the broader release process this
fits into. In short: `make cut-patch FROM=<prev-tag> TO=<new-tag>`
generates the file; it refuses on its own if the diff between those two
tags touches anything project-owned, which is the mechanical check that a
"patch" tag actually stayed patch-scoped.
