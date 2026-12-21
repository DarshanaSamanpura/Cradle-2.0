-- What a chat run over AG-UI answered and what it left waiting
-- (CRADLE-DECISIONS.md #113). raised_items: the inbox items the run raised —
-- approvals its calls were sent to, questions it asked; those addressed to the
-- person chatting are the thread's next run's to answer. agui_message_id: the
-- person's message the run answered, so a run that resumes never answers it twice.
ALTER TABLE seat_runs ADD COLUMN IF NOT EXISTS raised_items UUID[];
ALTER TABLE seat_runs ADD COLUMN IF NOT EXISTS agui_message_id TEXT;
