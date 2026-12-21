-- A withdrawn lesson the seat's memory already held is marked there too
-- (CRADLE-DECISIONS.md #97): HippoDb has no delete, so the fabric gets a fact
-- saying the correction was withdrawn. unlearned_at records that it did.
ALTER TABLE seat_corrections ADD COLUMN IF NOT EXISTS unlearned_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS seat_corrections_to_unlearn ON seat_corrections (withdrawn_at)
    WHERE taught_at IS NOT NULL AND withdrawn_at IS NOT NULL AND unlearned_at IS NULL;
