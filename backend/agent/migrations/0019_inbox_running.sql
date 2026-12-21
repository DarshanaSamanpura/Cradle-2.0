-- An approved proposal whose capability works outside the system — sends an
-- email, calls a model — runs with no transaction or row lock held
-- (CRADLE-DECISIONS.md #76). While it runs the item stays open, marked with when
-- the run started, so nobody approves it a second time meanwhile. The mark is
-- cleared when the run reports back; one left behind means the process stopped
-- mid-run, and the call may or may not have happened — a person checks, then
-- takes the item over or rejects it.
ALTER TABLE inbox_items ADD COLUMN IF NOT EXISTS running_since TIMESTAMPTZ;
