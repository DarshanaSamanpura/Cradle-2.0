-- Declared subscriptions and work claims. See
-- docs/reference/EVENT-DRIVEN-WORK.md §3, §6 and DECISIONS.md #24, #32.

-- Which business events an agent seat works on, declared by whoever manages it.
-- Retired, never deleted, like a delegation. pile and stuck_after_hours are for
-- sweeps and stuck states (§7, §8).
CREATE TABLE seat_subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seat_id UUID NOT NULL REFERENCES positions(id),
    event_key TEXT NOT NULL
        CHECK (event_key ~ '^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\.(succeeded|failed)$'),
    filter TEXT,
    filter_description TEXT,
    pile TEXT,
    stuck_after_hours INTEGER CHECK (stuck_after_hours > 0),
    declared_by UUID NOT NULL REFERENCES principals(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    retired_at TIMESTAMPTZ,
    retired_by UUID REFERENCES principals(id),
    CONSTRAINT a_filter_is_described
        CHECK (filter IS NULL
               OR (filter_description IS NOT NULL AND btrim(filter_description) <> ''))
);

CREATE UNIQUE INDEX seat_subscriptions_live
    ON seat_subscriptions (seat_id, event_key) WHERE retired_at IS NULL;
CREATE INDEX seat_subscriptions_by_event
    ON seat_subscriptions (event_key) WHERE retired_at IS NULL;

-- One claim per seat and case: whoever holds an unexpired claim is the only one
-- working that case for that seat. A lease that ran out — its pod died — can be
-- taken over.
CREATE TABLE work_claims (
    seat_id UUID NOT NULL REFERENCES positions(id),
    case_ref TEXT NOT NULL,
    claimed_by TEXT NOT NULL,
    claimed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (seat_id, case_ref)
);
