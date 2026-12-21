-- Reporting lines, dated: who each position reported to, and when. Moves are
-- already in the audit log, but the audit log is pruned by retention and keeps
-- only the new manager; this keeps "whose seat was above this one on that day"
-- answerable for as long as the chart exists — the question an escalation or a
-- delegation narrowed by a move is reviewed with. Dated rather than updated, as
-- position_holders are. See docs/reference/VIRTUAL-EMPLOYEES.md (chart
-- management) and DECISIONS.md.

CREATE TABLE position_reporting (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    position_id UUID NOT NULL REFERENCES positions(id),
    reports_to UUID REFERENCES positions(id),
    since TIMESTAMPTZ NOT NULL DEFAULT now(),
    until TIMESTAMPTZ,
    CONSTRAINT reporting_ends_after_it_starts CHECK (until IS NULL OR until >= since)
);

CREATE UNIQUE INDEX position_reporting_current
    ON position_reporting (position_id) WHERE until IS NULL;

-- Written by the database, not by each service: creating, moving, moving an
-- agent seat and importing a template all change reports_to, and a trigger
-- cannot be forgotten by the next one.
CREATE FUNCTION position_reporting_record() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.reports_to IS NOT DISTINCT FROM OLD.reports_to THEN
            RETURN NEW;
        END IF;
        UPDATE position_reporting SET until = now()
            WHERE position_id = NEW.id AND until IS NULL;
    END IF;
    INSERT INTO position_reporting (position_id, reports_to) VALUES (NEW.id, NEW.reports_to);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER positions_reporting_recorded
    AFTER INSERT OR UPDATE OF reports_to ON positions
    FOR EACH ROW EXECUTE FUNCTION position_reporting_record();

-- Positions that exist already: their current line, from when they were made.
-- An earlier move is not recoverable here; the audit log has it while retained.
INSERT INTO position_reporting (position_id, reports_to, since)
    SELECT id, reports_to, created_at FROM positions;
