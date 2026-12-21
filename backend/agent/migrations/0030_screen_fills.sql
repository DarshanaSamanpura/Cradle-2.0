-- What the Screen Assistant filled into a form (CRADLE-DECISIONS.md #100): the
-- record a fill's Undo marks, and later the "before" a person's correction is
-- compared with. One row per fill_form call; fields maps name -> {value, source}.
CREATE TABLE IF NOT EXISTS screen_fills (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seat_id UUID NOT NULL REFERENCES positions(id),
    tenant_id UUID,
    requested_by UUID NOT NULL REFERENCES users(id),
    form_id TEXT NOT NULL,
    fields JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    undone_at TIMESTAMPTZ,
    submitted_at TIMESTAMPTZ,
    CHECK (undone_at IS NULL OR submitted_at IS NULL)
);
CREATE INDEX IF NOT EXISTS screen_fills_by_person
    ON screen_fills (requested_by, created_at);
