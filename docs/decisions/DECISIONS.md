# Decisions log

> **This project's decisions.** Referenced from `AGENT.md §13`. Number them from #1,
> "next available". Cradle's own decisions are in `CRADLE-DECISIONS.md` beside this
> file, cited as `CRADLE-DECISIONS.md #N`; a Cradle upgrade replaces that file and
> never touches this one, so the two never collide.
>
> Append-only — never delete, never edit an existing row; supersede with a new
> entry that links back via the Supersedes column.
>
> **After merging a branch that touched this file:** run `make audit-decisions`.
> Two branches can independently compute the same "next available" #, and a
> merge conflict resolved by keeping both rows leaves a real duplicate. If
> one's found, run `make fix-decisions` — it renumbers the losing row via
> each row's actual git-blame commit date (earliest keeps the number) and
> cascades the rename into the Supersedes column and any `Decision N`
> cross-reference elsewhere. That renumbering is a bookkeeping repair, not
> the "never edit an existing row" edit this note prohibits — the
> Decision/Rationale text itself is never touched, only the # index.

| # | Date | Decision | Rationale | Supersedes |
|---|------|----------|-----------|------------|
| 1 | TBD  | Initialized via Cradle wizard | First entry | — |
