-- Pre-approval under a rule (CRADLE-DECISIONS.md #95). An external capability
-- pre-authorized for an agent seat may carry a condition, in the limits' language:
-- the agent acts without asking only while it holds. No condition keeps today's
-- meaning, "always". preauthorized_by is who set the rule, kept when the row is
-- re-written for a limit change (granted_by then names the limit's author).
ALTER TABLE delegations ADD COLUMN IF NOT EXISTS preauthorized_when TEXT;
ALTER TABLE delegations ADD COLUMN IF NOT EXISTS preauthorized_when_description TEXT;
ALTER TABLE delegations ADD COLUMN IF NOT EXISTS preauthorized_by UUID REFERENCES principals(id);
ALTER TABLE delegations ADD CONSTRAINT delegations_rule_is_preauthorized
    CHECK (preauthorized_when IS NULL
           OR (preauthorized AND preauthorized_when_description IS NOT NULL));

-- Every call that ran without asking because its rule held: which rule (the
-- delegation row, so its text at the time), for which seat and case. Written with
-- the call's reservation and removed with it if the call fails; joined to the
-- audit log and the case journal by correlation id.
CREATE TABLE IF NOT EXISTS preapproved_calls (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id TEXT,
    seat_id UUID NOT NULL REFERENCES positions(id) ON DELETE CASCADE,
    delegation_id UUID NOT NULL REFERENCES delegations(id),
    capability TEXT NOT NULL,
    case_ref TEXT,
    correlation_id TEXT,
    at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS preapproved_calls_by_correlation
    ON preapproved_calls (correlation_id);
CREATE INDEX IF NOT EXISTS preapproved_calls_by_seat ON preapproved_calls (seat_id, at);
