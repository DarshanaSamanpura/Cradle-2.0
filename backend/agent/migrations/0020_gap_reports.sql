-- Gap reports: an agent says "this is missing in my world" once, as an inbox item
-- of kind 'gap', instead of in every draft it writes (CRADLE-DECISIONS.md #88).
-- A repeat adds to the open item and counts it in times_raised; topic is the
-- project's declared gap topic, or null for an undeclared gap.
ALTER TABLE inbox_items DROP CONSTRAINT inbox_items_kind_check;
ALTER TABLE inbox_items ADD CONSTRAINT inbox_items_kind_check
    CHECK (kind IN ('beyond_limits', 'confirmation', 'question', 'budget', 'vacancy', 'stuck',
                    'gap'));
ALTER TABLE inbox_items ADD COLUMN IF NOT EXISTS times_raised INTEGER NOT NULL DEFAULT 1
    CHECK (times_raised > 0);
ALTER TABLE inbox_items ADD COLUMN IF NOT EXISTS topic TEXT;
