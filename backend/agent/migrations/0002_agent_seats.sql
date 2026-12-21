-- Agent seats and delegation. See docs/reference/VIRTUAL-EMPLOYEES.md §3–§4,
-- DECISIONS.md #13, #19, #20.
--
-- An agent seat is a position held by an agent principal: the position keeps
-- the job (its delegations, its memory pointer, its record), the holder is
-- what runs, and replacing the agent leaves the seat as it was.

-- 'human' seats get authority from groups, 'agent' seats from delegation by
-- the seat above. Fixed when the position is created.
ALTER TABLE positions ADD COLUMN seat_type TEXT NOT NULL DEFAULT 'human'
    CHECK (seat_type IN ('human', 'agent'));

-- Where an agent seat's memory lives. Named when the seat is created; the
-- fabric itself is created when the agent first runs.
ALTER TABLE positions ADD COLUMN fabric_name TEXT;

-- The implicit seat of a person in a deployment that models no chart: owns
-- their agent seats, carries their own groups, and is never held or shown.
ALTER TABLE positions ADD COLUMN implicit_for UUID REFERENCES principals(id);
CREATE UNIQUE INDEX positions_one_implicit_seat_per_person
    ON positions (implicit_for) WHERE implicit_for IS NOT NULL AND retired_at IS NULL;

ALTER TABLE positions ADD CONSTRAINT agent_seat_reports_to_a_seat
    CHECK (seat_type <> 'agent' OR reports_to IS NOT NULL);
ALTER TABLE positions ADD CONSTRAINT agent_seat_names_its_fabric
    CHECK (seat_type <> 'agent' OR fabric_name IS NOT NULL);
ALTER TABLE positions ADD CONSTRAINT implicit_seat_is_human_and_off_the_chart
    CHECK (implicit_for IS NULL OR (seat_type = 'human' AND reports_to IS NULL));

-- An implicit seat has no manager but is not the chart's root.
DROP INDEX positions_one_root_per_tenant;
CREATE UNIQUE INDEX positions_one_root_per_tenant
    ON positions ((COALESCE(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)))
    WHERE reports_to IS NULL AND retired_at IS NULL AND implicit_for IS NULL;

-- One capability per row, shared from the parent seat and kept by it.
-- Revoked rather than deleted, so the record of what an agent could do, and
-- when, survives.
CREATE TABLE delegations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seat_id UUID NOT NULL REFERENCES positions(id),
    function_id UUID NOT NULL REFERENCES system_functions(id),
    granted_by UUID NOT NULL REFERENCES principals(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at TIMESTAMPTZ,
    revoked_by UUID REFERENCES principals(id)
);

CREATE UNIQUE INDEX delegations_live
    ON delegations (seat_id, function_id) WHERE revoked_at IS NULL;

CREATE TRIGGER delegations_changed
    AFTER INSERT OR UPDATE OR DELETE ON delegations
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();
CREATE TRIGGER delegations_truncated
    AFTER TRUNCATE ON delegations FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
