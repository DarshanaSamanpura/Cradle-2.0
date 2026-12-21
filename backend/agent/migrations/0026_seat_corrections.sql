-- Corrections: what a person changed in an agent's proposal before approving it
-- (CRADLE-DECISIONS.md #96). One row when the approved version differs from the
-- agent's first: the fields that changed, before and after, the note, who. Every
-- correction is kept — it is part of the audit — and it is taught to the seat
-- unless the person said not to or the capability's corrections are one-offs
-- (teach). taught_at is set once the seat's memory holds it (#97); withdrawn_at
-- once a person takes the lesson back. Never deleted.
CREATE TABLE IF NOT EXISTS seat_corrections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seat_id UUID NOT NULL REFERENCES positions(id) ON DELETE CASCADE,
    tenant_id TEXT,
    item_id UUID NOT NULL REFERENCES inbox_items(id),
    capability TEXT NOT NULL,
    case_ref TEXT,
    before JSONB NOT NULL,
    after JSONB NOT NULL,
    changed TEXT[] NOT NULL CHECK (cardinality(changed) > 0),
    note TEXT,
    corrected_by UUID NOT NULL REFERENCES principals(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    teach BOOLEAN NOT NULL,
    taught_at TIMESTAMPTZ,
    withdrawn_at TIMESTAMPTZ,
    withdrawn_by UUID REFERENCES principals(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS seat_corrections_one_per_item ON seat_corrections (item_id);
CREATE INDEX IF NOT EXISTS seat_corrections_by_seat ON seat_corrections (seat_id, created_at);
CREATE INDEX IF NOT EXISTS seat_corrections_to_teach ON seat_corrections (created_at)
    WHERE teach AND taught_at IS NULL AND withdrawn_at IS NULL;
