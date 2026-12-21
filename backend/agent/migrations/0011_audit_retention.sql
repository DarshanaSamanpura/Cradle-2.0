-- Audit retention. See agent/events/retention.py and AUTHORIZATION.md §7.

-- The retention job deletes the oldest records first, in batches; without an
-- index on when they happened, every batch would scan the whole table.
CREATE INDEX IF NOT EXISTS audit_log_occurred_idx ON audit_log (occurred_at);
