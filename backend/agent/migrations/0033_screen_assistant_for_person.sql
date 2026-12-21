-- The Screen Assistant reads for the person asking (CRADLE-DECISIONS.md #104): the
-- audit names that person, and its capabilities come from the declared forms, not
-- from delegations — the ones #101 made from the System Administrator's seat are
-- revoked (kept, as every revoked delegation is).
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS on_behalf_of TEXT;
CREATE INDEX IF NOT EXISTS audit_log_on_behalf_idx
    ON audit_log (on_behalf_of, occurred_at) WHERE on_behalf_of IS NOT NULL;
UPDATE delegations SET revoked_at = now()
    WHERE revoked_at IS NULL
    AND seat_id IN (SELECT id FROM positions WHERE seat_kind = 'screen_assistant');
