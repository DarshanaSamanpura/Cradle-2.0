-- Per-seat budgets. See docs/reference/INBOX.md §8 and DECISIONS.md #25, #31.

-- A cap on one ledger metric for one period, set by whoever manages the agent
-- seat. Spend is the ledger (seat_ledger); at warn_at x cap the owner is told,
-- at the cap the agent starts no new work.
CREATE TABLE seat_budgets (
    seat_id UUID NOT NULL REFERENCES positions(id),
    metric TEXT NOT NULL CHECK (metric ~ '^[a-z][a-z0-9_]*$'),
    period TEXT NOT NULL CHECK (period IN ('day', 'week', 'month')),
    cap DOUBLE PRECISION NOT NULL CHECK (cap > 0),
    warn_at DOUBLE PRECISION NOT NULL DEFAULT 0.8 CHECK (warn_at > 0 AND warn_at <= 1),
    set_by UUID NOT NULL REFERENCES principals(id),
    set_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (seat_id, metric, period)
);

-- Which warnings have been raised, once per budget and period, whichever
-- replica's job got there first.
CREATE TABLE budget_alerts (
    seat_id UUID NOT NULL REFERENCES positions(id),
    metric TEXT NOT NULL,
    period TEXT NOT NULL,
    period_start DATE NOT NULL,
    raised_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (seat_id, metric, period, period_start)
);

-- A seat's budgets are resolved with its permissions, so a change must reach
-- the permission cache like any other change of authority.
CREATE TRIGGER seat_budgets_changed
    AFTER INSERT OR UPDATE OR DELETE ON seat_budgets
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();
CREATE TRIGGER seat_budgets_truncated
    AFTER TRUNCATE ON seat_budgets FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
