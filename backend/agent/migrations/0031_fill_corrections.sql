-- A correction comes from an inbox item or from a fill (CRADLE-DECISIONS.md #102):
-- what a person changed in what the Screen Assistant filled before they saved the
-- form. A fill's correction names the fill and its form, not an item or a
-- capability. untaught lists the changed fields kept but never taught — the
-- form's never_teach (an amount); the others are taught as before.
ALTER TABLE seat_corrections ALTER COLUMN item_id DROP NOT NULL;
ALTER TABLE seat_corrections ALTER COLUMN capability DROP NOT NULL;
ALTER TABLE seat_corrections ADD COLUMN IF NOT EXISTS fill_id UUID REFERENCES screen_fills(id);
ALTER TABLE seat_corrections ADD COLUMN IF NOT EXISTS form_id TEXT;
ALTER TABLE seat_corrections ADD COLUMN IF NOT EXISTS untaught TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE seat_corrections ADD CONSTRAINT seat_corrections_one_source CHECK (
    (item_id IS NOT NULL AND capability IS NOT NULL AND fill_id IS NULL AND form_id IS NULL)
    OR (fill_id IS NOT NULL AND form_id IS NOT NULL AND item_id IS NULL
        AND capability IS NULL));
CREATE UNIQUE INDEX IF NOT EXISTS seat_corrections_one_per_fill ON seat_corrections (fill_id);
