-- A chat run's AG-UI thread and run, as the client named them (CRADLE-DECISIONS.md
-- #112): what ties a run in seat_runs to the conversation and the stream that asked
-- for it. Null for runs woken by an event, a schedule or a pile, and for chat over
-- the legacy /api/chat/stream.
ALTER TABLE seat_runs ADD COLUMN IF NOT EXISTS agui_thread_id TEXT;
ALTER TABLE seat_runs ADD COLUMN IF NOT EXISTS agui_run_id TEXT;
CREATE INDEX IF NOT EXISTS seat_runs_agui_thread_idx
    ON seat_runs (agui_thread_id) WHERE agui_thread_id IS NOT NULL;
