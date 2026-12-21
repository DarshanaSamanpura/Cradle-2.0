-- Scheduled work: when an agent seat is woken without an event.
-- See agent/services/org_schedules/ and EVENT-DRIVEN-WORK.md §10.

-- A schedule belongs to an agent seat; exactly one of a recurrence rule (RFC
-- 5545, read in `timezone`, anchored at `starts_at`) or a single moment
-- (`run_at`). `next_run_at` is null once a one-off has run or a rule is spent.
-- Deleting marks the row, never removes it: the case journal and the audit
-- trail still name the schedule that started past runs.
CREATE TABLE IF NOT EXISTS schedules (
    id UUID PRIMARY KEY,
    seat_id UUID NOT NULL REFERENCES positions(id),
    tenant_id UUID,
    instruction TEXT NOT NULL CHECK (btrim(instruction) <> '' AND length(instruction) <= 2000),
    rrule TEXT,
    run_at TIMESTAMPTZ,
    timezone TEXT NOT NULL,
    starts_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    next_run_at TIMESTAMPTZ,
    last_run_at TIMESTAMPTZ,
    created_by UUID NOT NULL REFERENCES principals(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ,
    deleted_at TIMESTAMPTZ,
    deleted_by UUID,
    CONSTRAINT schedule_rule_or_time CHECK ((rrule IS NULL) <> (run_at IS NULL))
);

-- The firing job's question, every tick: which live schedules are due?
CREATE INDEX IF NOT EXISTS schedules_due_idx
    ON schedules (next_run_at) WHERE deleted_at IS NULL AND next_run_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS schedules_seat_idx
    ON schedules (seat_id) WHERE deleted_at IS NULL;
