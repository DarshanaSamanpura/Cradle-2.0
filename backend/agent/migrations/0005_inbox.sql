-- The inbox and the risk gate. See docs/reference/INBOX.md and DECISIONS.md
-- #22, #23, #31.

-- An external capability the seat above lets the agent use without asking each
-- time, still within its conditions. Never meaningful for irreversible ones;
-- the service refuses to set it there.
ALTER TABLE delegations ADD COLUMN preauthorized BOOLEAN NOT NULL DEFAULT false;

-- How long an item the agent raises waits before it moves up the chart.
ALTER TABLE positions ADD COLUMN item_deadline_hours INTEGER NOT NULL DEFAULT 48
    CHECK (item_deadline_hours > 0);

CREATE TABLE inbox_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID,
    kind TEXT NOT NULL
        CHECK (kind IN ('beyond_limits', 'confirmation', 'question', 'budget', 'vacancy')),
    addressed_to UUID NOT NULL REFERENCES positions(id),
    raised_by_seat UUID REFERENCES positions(id),
    raised_by UUID REFERENCES principals(id),
    title TEXT NOT NULL CHECK (btrim(title) <> ''),
    case_ref TEXT,
    correlation_id TEXT,
    dedupe_key TEXT,
    state TEXT NOT NULL DEFAULT 'open'
        CHECK (state IN ('open', 'approved', 'rejected', 'taken_over', 'cancelled')),
    deadline TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at TIMESTAMPTZ,
    resolved_by UUID REFERENCES principals(id),
    resolution_note TEXT,
    CONSTRAINT resolved_items_say_when CHECK ((state = 'open') = (resolved_at IS NULL))
);

-- A retrying agent reuses its open item rather than flooding its owner.
CREATE UNIQUE INDEX inbox_items_open_dedupe
    ON inbox_items (dedupe_key) WHERE state = 'open' AND dedupe_key IS NOT NULL;
CREATE INDEX inbox_items_open_by_seat ON inbox_items (addressed_to) WHERE state = 'open';

-- Immutable: a correction or revision is a new version, so what a person
-- approved can always be shown exactly as they saw it.
CREATE TABLE inbox_proposals (
    item_id UUID NOT NULL REFERENCES inbox_items(id),
    version INTEGER NOT NULL CHECK (version > 0),
    capability TEXT NOT NULL,
    arguments JSONB NOT NULL,
    -- False when the call's arguments were not plain JSON: shown, never executed.
    executable BOOLEAN NOT NULL DEFAULT true,
    reasons TEXT,
    proposed_by UUID NOT NULL REFERENCES principals(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (item_id, version)
);

-- The item's conversation, and its history: state changes are system messages.
CREATE TABLE inbox_messages (
    item_id UUID NOT NULL REFERENCES inbox_items(id),
    seq INTEGER NOT NULL CHECK (seq > 0),
    author_kind TEXT NOT NULL CHECK (author_kind IN ('person', 'agent', 'system')),
    author_id UUID REFERENCES principals(id),
    body TEXT NOT NULL CHECK (btrim(body) <> ''),
    version_seen INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (item_id, seq),
    CONSTRAINT people_and_agents_are_named CHECK ((author_kind = 'system') = (author_id IS NULL))
);

-- Every attempt to carry out an approval, as the person who approved it.
CREATE TABLE inbox_executions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    item_id UUID NOT NULL REFERENCES inbox_items(id),
    version INTEGER NOT NULL,
    executed_by UUID NOT NULL REFERENCES principals(id),
    acting_seat UUID REFERENCES positions(id),
    approved_by_message INTEGER,
    outcome TEXT NOT NULL CHECK (outcome IN ('succeeded', 'failed')),
    failure TEXT,
    result JSONB,
    executed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX inbox_executions_by_item ON inbox_executions (item_id);
