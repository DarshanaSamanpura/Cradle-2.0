-- Buddies (CRADLE-DECISIONS.md #114): every person on the chart has one chat-only
-- personal agent, opened by Cradle beneath their implicit seat; an administrator
-- switches them off (a pause) or on for people off the chart, narrows them and
-- sets their daily calls. agent/seats/buddies.py keeps the seats in step.

-- A seat kind of its own, naming whose buddy it is.
-- 0029's check spans two columns, so PostgreSQL named it itself: drop it by what it says.
DO $$
DECLARE
    c text;
BEGIN
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'positions'::regclass AND contype = 'c'
             AND pg_get_constraintdef(oid) LIKE '%seat_kind%' LOOP
        EXECUTE format('ALTER TABLE positions DROP CONSTRAINT %I', c);
    END LOOP;
END
$$;
ALTER TABLE positions ADD CONSTRAINT positions_seat_kind_check
    CHECK (seat_kind IS NULL OR (seat_kind IN ('screen_assistant', 'buddy')
                                 AND seat_type = 'agent'));
ALTER TABLE positions ADD COLUMN IF NOT EXISTS buddy_for UUID REFERENCES principals(id);
ALTER TABLE positions ADD CONSTRAINT buddy_names_its_person
    CHECK ((seat_kind = 'buddy') = (buddy_for IS NOT NULL));
CREATE UNIQUE INDEX IF NOT EXISTS positions_one_buddy_per_person
    ON positions (buddy_for) WHERE buddy_for IS NOT NULL AND retired_at IS NULL;
-- Stopped by an administrator's switch: only org_buddy:switch lifts it, never a
-- seat manager's resume.
ALTER TABLE positions ADD COLUMN IF NOT EXISTS stopped_by_switch BOOLEAN NOT NULL DEFAULT false;

-- On or off, for a group or one person. The person's own row beats their groups';
-- among groups, off wins.
CREATE TABLE IF NOT EXISTS buddy_switches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID,
    scope TEXT NOT NULL CHECK (scope IN ('group', 'person')),
    target_id UUID NOT NULL,
    switched_on BOOLEAN NOT NULL,
    set_by UUID NOT NULL REFERENCES principals(id),
    set_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (scope, target_id)
);

-- A capability a buddy does not use: withheld by its person, or for a group by
-- an administrator.
CREATE TABLE IF NOT EXISTS buddy_withheld (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID,
    scope TEXT NOT NULL CHECK (scope IN ('group', 'person')),
    target_id UUID NOT NULL,
    capability TEXT NOT NULL,
    set_by UUID NOT NULL REFERENCES principals(id),
    set_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (scope, target_id, capability)
);

-- Calls a day: the company's two defaults (on_chart true / false, target_id
-- NULL), a group's, a person's. The most specific applies; among groups, the
-- lowest.
CREATE TABLE IF NOT EXISTS buddy_budgets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID,
    scope TEXT NOT NULL CHECK (scope IN ('company', 'group', 'person')),
    target_id UUID,
    on_chart BOOLEAN,
    calls_per_day INTEGER NOT NULL CHECK (calls_per_day >= 0),
    set_by UUID NOT NULL REFERENCES principals(id),
    set_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((scope = 'company') = (target_id IS NULL)),
    CHECK ((scope = 'company') = (on_chart IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS buddy_budgets_one
    ON buddy_budgets ((COALESCE(tenant_id::text, '')), scope,
                      (COALESCE(target_id::text, '')), (COALESCE(on_chart::text, '')));

-- A buddy's permissions depend on what is withheld from it, for its person and
-- for the groups of its person and of the seats they hold — so a change to any
-- of these tells the buddies it touches, not only the principal changed.
CREATE OR REPLACE FUNCTION buddy_notify_member(pid uuid) RETURNS void
    LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify('cradle_authz', 'principal:' || b.id)
    FROM positions b
    WHERE b.seat_kind = 'buddy' AND (b.buddy_for = pid OR b.buddy_for IN (
        SELECT h.holder_id FROM position_holders h WHERE h.position_id = pid));
END
$$;

CREATE OR REPLACE FUNCTION buddy_notify_row() RETURNS trigger
    LANGUAGE plpgsql AS $$
DECLARE
    rec jsonb;
BEGIN
    rec := to_jsonb(CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END);
    IF TG_TABLE_NAME = 'principal_groups' THEN
        PERFORM buddy_notify_member((rec ->> 'principal_id')::uuid);
    ELSIF TG_TABLE_NAME = 'position_holders' THEN
        PERFORM buddy_notify_member((rec ->> 'holder_id')::uuid);
    ELSIF rec ->> 'scope' = 'person' THEN
        PERFORM buddy_notify_member((rec ->> 'target_id')::uuid);
    ELSE
        PERFORM pg_notify('cradle_authz', '*');
    END IF;
    RETURN NULL;
END
$$;

CREATE TRIGGER buddy_principal_groups_changed
    AFTER INSERT OR UPDATE OR DELETE ON principal_groups
    FOR EACH ROW EXECUTE FUNCTION buddy_notify_row();
CREATE TRIGGER buddy_position_holders_changed
    AFTER INSERT OR UPDATE OR DELETE ON position_holders
    FOR EACH ROW EXECUTE FUNCTION buddy_notify_row();
CREATE TRIGGER buddy_withheld_changed
    AFTER INSERT OR UPDATE OR DELETE ON buddy_withheld
    FOR EACH ROW EXECUTE FUNCTION buddy_notify_row();
CREATE TRIGGER buddy_withheld_truncated
    AFTER TRUNCATE ON buddy_withheld FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
