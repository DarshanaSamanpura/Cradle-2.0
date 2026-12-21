-- A case an agent has handed to someone else (CRADLE-DECISIONS.md #69): the sweep
-- leaves it alone until that someone answers, instead of waking the agent every
-- tick to raise the same request again.
--   waiting_on 'person'  — set by Cradle when a run ends with an open inbox item the
--                          seat raised; over when that item is decided (and the
--                          sweep re-checks the item is still open, so it can never
--                          strand a case).
--   waiting_on 'outside' — set by the agent's wait_for_outside_reply tool, always
--                          with a time limit; over when waiting_until passes.
-- A new claim on the case — a fresh event — clears it: the run starts over.
ALTER TABLE work_claims ADD COLUMN IF NOT EXISTS waiting_on TEXT
    CHECK (waiting_on IN ('person', 'outside'));
ALTER TABLE work_claims ADD COLUMN IF NOT EXISTS waiting_item UUID;
ALTER TABLE work_claims ADD COLUMN IF NOT EXISTS waiting_until TIMESTAMPTZ;
ALTER TABLE work_claims ADD COLUMN IF NOT EXISTS waiting_reason TEXT;
ALTER TABLE work_claims ADD CONSTRAINT work_claims_waiting_shape CHECK (
    (waiting_on IS NULL AND waiting_item IS NULL AND waiting_until IS NULL)
    OR (waiting_on = 'person' AND waiting_item IS NOT NULL)
    OR (waiting_on = 'outside' AND waiting_until IS NOT NULL));
CREATE INDEX IF NOT EXISTS work_claims_waiting_item ON work_claims (waiting_item)
    WHERE waiting_item IS NOT NULL;
