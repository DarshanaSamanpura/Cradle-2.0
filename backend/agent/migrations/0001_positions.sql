-- Positions: boxes on the organization chart, held by people (and, from the
-- next phase step, by agents). A position is a principal so it can hold group
-- grants and restrictions through the tables that already exist, but it never
-- calls anything. See docs/reference/VIRTUAL-EMPLOYEES.md §2, DECISIONS.md #18.

ALTER TABLE principals DROP CONSTRAINT principals_kind_check;
ALTER TABLE principals ADD CONSTRAINT principals_kind_check
    CHECK (kind IN ('human', 'agent', 'position'));
ALTER TABLE principals ADD CONSTRAINT principal_position_has_no_owner
    CHECK (kind <> 'position' OR owner_id IS NULL);

CREATE TABLE positions (
    id UUID PRIMARY KEY REFERENCES principals(id),
    title TEXT NOT NULL CHECK (btrim(title) <> ''),
    reports_to UUID REFERENCES positions(id),
    tenant_id UUID,
    created_by UUID NOT NULL REFERENCES principals(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    retired_at TIMESTAMPTZ,
    CONSTRAINT position_not_its_own_manager CHECK (reports_to IS NULL OR reports_to <> id)
);

CREATE INDEX positions_reports_to_idx ON positions (reports_to);

-- One live root per tenant: escalation "up the chart" must end in one place.
CREATE UNIQUE INDEX positions_one_root_per_tenant
    ON positions ((COALESCE(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)))
    WHERE reports_to IS NULL AND retired_at IS NULL;

-- Holdings are dated rather than deleted, so the audit can always answer who
-- held a seat when something was done in it.
CREATE TABLE position_holders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    position_id UUID NOT NULL REFERENCES positions(id),
    holder_id UUID NOT NULL REFERENCES principals(id),
    since TIMESTAMPTZ NOT NULL DEFAULT now(),
    until TIMESTAMPTZ,
    appointed_by UUID REFERENCES principals(id),
    CONSTRAINT holding_ends_after_it_starts CHECK (until IS NULL OR until >= since)
);

CREATE UNIQUE INDEX position_holders_current
    ON position_holders (position_id, holder_id) WHERE until IS NULL;
CREATE INDEX position_holders_by_holder
    ON position_holders (holder_id) WHERE until IS NULL;

-- Cache invalidation, as for the other authorization tables. authz_notify_for
-- (agent/authz/schema.py) tells a holder their seats changed; a change to a
-- position itself clears everything, which is rare enough not to matter.
CREATE TRIGGER position_holders_changed
    AFTER INSERT OR UPDATE OR DELETE ON position_holders
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();
CREATE TRIGGER positions_changed
    AFTER INSERT OR UPDATE OR DELETE ON positions
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();
CREATE TRIGGER position_holders_truncated
    AFTER TRUNCATE ON position_holders FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
CREATE TRIGGER positions_truncated
    AFTER TRUNCATE ON positions FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
