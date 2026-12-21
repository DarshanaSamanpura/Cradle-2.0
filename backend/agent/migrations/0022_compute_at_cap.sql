-- What an agent seat does at its compute (tokens) budget's cap: 'stop' or
-- 'measure'; null follows the application's COMPUTE_AT_CAP (CRADLE-DECISIONS.md #90).
-- On positions, so the permission cache's positions trigger carries a change.
ALTER TABLE positions ADD COLUMN IF NOT EXISTS compute_at_cap TEXT
    CHECK (compute_at_cap IN ('stop', 'measure'));
