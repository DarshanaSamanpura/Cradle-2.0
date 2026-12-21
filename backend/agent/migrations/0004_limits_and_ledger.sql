-- Limits: a condition on a delegation, and the ledger it reads.
-- See docs/reference/VIRTUAL-EMPLOYEES.md §4 ("Limits: conditions on the
-- delegation, at the gate") and DECISIONS.md #21, #30.

-- A CEL expression the call must satisfy for the agent to act alone, and the
-- plain-language sentence a person approved it as. Changing a condition revokes
-- the delegation row and adds a new one, so the history of an agent's limits is
-- the history of its delegations.
ALTER TABLE delegations ADD COLUMN condition TEXT;
ALTER TABLE delegations ADD COLUMN condition_description TEXT;
ALTER TABLE delegations ADD CONSTRAINT a_condition_is_described
    CHECK (condition IS NULL
           OR (condition_description IS NOT NULL AND btrim(condition_description) <> ''));

-- Running totals per agent seat, per metric and period, written in the same
-- transaction as the action that adds to them. Never counted from events: the
-- bus publishes after commit with an accepted crash window, and a total that
-- undercounts is a limit that fails open.
CREATE TABLE seat_ledger (
    seat_id UUID NOT NULL REFERENCES positions(id),
    metric TEXT NOT NULL,
    period TEXT NOT NULL CHECK (period IN ('day', 'week', 'month')),
    period_start DATE NOT NULL,
    amount DOUBLE PRECISION NOT NULL DEFAULT 0,
    PRIMARY KEY (seat_id, metric, period, period_start)
);
