-- The Screen Assistant (CRADLE-DECISIONS.md #99): Cradle's one system agent, a seat
-- of its own kind, one per company, beneath the System Administrator (#98).
ALTER TABLE positions ADD COLUMN IF NOT EXISTS seat_kind TEXT
    CHECK (seat_kind IS NULL OR (seat_kind = 'screen_assistant' AND seat_type = 'agent'));
CREATE UNIQUE INDEX IF NOT EXISTS positions_one_screen_assistant
    ON positions ((COALESCE(tenant_id::text, '')))
    WHERE seat_kind = 'screen_assistant' AND retired_at IS NULL;
-- Who asked, for a chat run: a shared seat's use per person (#99).
ALTER TABLE seat_runs ADD COLUMN IF NOT EXISTS requested_by UUID;
CREATE INDEX IF NOT EXISTS seat_runs_by_person ON seat_runs (seat_id, requested_by)
    WHERE requested_by IS NOT NULL;
