-- Every agent run, recorded: why it ran, how it ended, what it used
-- (CRADLE-DECISIONS.md #89). One row per wake-up of an agent seat — an event, a
-- schedule or a pile — and per chat turn with it. Kept SEAT_RUNS_KEEP_DAYS.
CREATE TABLE IF NOT EXISTS seat_runs (
    id UUID PRIMARY KEY,
    seat_id UUID NOT NULL REFERENCES positions(id) ON DELETE CASCADE,
    tenant_id UUID,
    trigger TEXT NOT NULL CHECK (trigger IN ('event', 'schedule', 'sweep', 'chat')),
    event_key TEXT,
    case_ref TEXT,
    correlation_id TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    outcome TEXT CHECK (outcome IN ('done', 'failed', 'timed_out', 'refused')),
    refused_why TEXT,
    llm_rounds INTEGER NOT NULL DEFAULT 0,
    tokens_in BIGINT NOT NULL DEFAULT 0,
    tokens_out BIGINT NOT NULL DEFAULT 0,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    writes INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS seat_runs_seat_idx ON seat_runs (seat_id, started_at);
CREATE INDEX IF NOT EXISTS seat_runs_started_idx ON seat_runs (started_at);
