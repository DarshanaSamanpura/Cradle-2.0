-- Sweeps and stuck states. See docs/reference/EVENT-DRIVEN-WORK.md §7, §8.

-- A case sitting too long in a seat's pile raises a 'stuck' item.
ALTER TABLE inbox_items DROP CONSTRAINT inbox_items_kind_check;
ALTER TABLE inbox_items ADD CONSTRAINT inbox_items_kind_check
    CHECK (kind IN ('beyond_limits', 'confirmation', 'question', 'budget', 'vacancy', 'stuck'));

-- When a seat last finished a run on a case. A claim is no longer deleted when a
-- run ends: it is expired and stamped, so a sweep does not wake an agent again
-- about a case it has just looked at — a case parked waiting for its owner
-- would otherwise cost a model call every tick.
ALTER TABLE work_claims ADD COLUMN finished_at TIMESTAMPTZ;
