-- An item past its deadline at the top of the chart has nowhere to go: it is
-- marked overdue once, rather than re-announced on every tick of the job runner.
-- See docs/reference/INBOX.md §6.

ALTER TABLE inbox_items ADD COLUMN overdue BOOLEAN NOT NULL DEFAULT false;

CREATE INDEX inbox_items_due ON inbox_items (deadline) WHERE state = 'open' AND NOT overdue;
