-- How many sweep runs in a row found nothing to do on a case: the sweep backs
-- off twice as long after each (CRADLE-DECISIONS.md #91). Reset by a run that
-- writes and by an event about the case.
ALTER TABLE work_claims ADD COLUMN IF NOT EXISTS quiet_runs INTEGER NOT NULL DEFAULT 0
    CHECK (quiet_runs >= 0);
