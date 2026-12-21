-- The case journal: every successful action on a case, written in the same
-- transaction as the action. See docs/reference/EVENT-DRIVEN-WORK.md §4 and
-- DECISIONS.md #24, #32.
--
-- A case is any record a capability acts on: case_ref is its resource and id,
-- 'invoice:4471'. related holds the other cases the action touched, so an
-- invoice's history continues into the payment run it joined.

-- Ids are text, as in audit_log: a bookkeeping write must never be what makes
-- an action fail.
CREATE TABLE case_journal (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id TEXT,
    case_ref TEXT NOT NULL CHECK (case_ref ~ '^[a-z][a-z0-9_]*:.+$'),
    related TEXT[] NOT NULL DEFAULT '{}',
    capability TEXT NOT NULL,
    seat_id TEXT,
    actor_id TEXT NOT NULL,
    actor_kind TEXT NOT NULL,
    item_id TEXT,
    approval_message INTEGER,
    correlation_id TEXT,
    at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX case_journal_by_case ON case_journal (case_ref, at);
CREATE INDEX case_journal_by_related ON case_journal USING gin (related);
