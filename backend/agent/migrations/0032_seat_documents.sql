-- Documents a kind of seat knows, one row per section loaded into a seat's fabric
-- (CRADLE-DECISIONS.md #103). A changed or removed section is superseded, never
-- deleted: HippoDb deletes nothing, so the old concept is told (unlearned_at).
CREATE TABLE IF NOT EXISTS seat_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seat_id UUID NOT NULL REFERENCES positions(id),
    doc TEXT NOT NULL,
    section TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    loaded_at TIMESTAMPTZ,
    superseded_at TIMESTAMPTZ,
    unlearned_at TIMESTAMPTZ,
    CHECK (unlearned_at IS NULL OR (loaded_at IS NOT NULL AND superseded_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS seat_documents_current
    ON seat_documents (seat_id, doc, section) WHERE superseded_at IS NULL;
CREATE INDEX IF NOT EXISTS seat_documents_to_write
    ON seat_documents (created_at) WHERE unlearned_at IS NULL;
