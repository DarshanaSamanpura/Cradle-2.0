-- A group may hold every capability, or every capability on one resource, as a
-- live pattern (CRADLE-DECISIONS.md #68): '*' or '<resource>:*', matched against
-- the catalog whenever permissions are computed, so a capability added later — a
-- Cradle upgrade, a project's new one, a rename — is held without a re-grant.
-- Patterns are added only by `make authz-grant`; an administrator may remove one.
CREATE TABLE IF NOT EXISTS group_capability_patterns (
    group_id UUID NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    pattern TEXT NOT NULL CHECK (pattern = '*' OR pattern ~ '^[a-z][a-z0-9_]*:\*$'),
    granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (group_id, pattern)
);

-- What each group grants: its explicit capabilities, and the live capabilities
-- its patterns match (``pattern`` says which, NULL for an explicit grant). A
-- resource pattern compares the whole resource name, never a LIKE, so 'org:*'
-- cannot reach 'org_agent:…'. Retired capabilities never match a pattern.
CREATE OR REPLACE VIEW group_grants AS
    SELECT gf.group_id, gf.function_id, NULL::text AS pattern
    FROM group_functions gf
    UNION ALL
    SELECT p.group_id, f.id, p.pattern
    FROM group_capability_patterns p
    JOIN system_functions f ON f.retired_at IS NULL
        AND (p.pattern = '*' OR p.pattern = split_part(f.key, ':', 1) || ':*');

-- A pattern changes what members of the group hold: clear every permission cache.
-- (A capability added to the catalog already does, through system_functions.)
CREATE OR REPLACE TRIGGER group_capability_patterns_changed
    AFTER INSERT OR UPDATE OR DELETE ON group_capability_patterns
    FOR EACH ROW EXECUTE FUNCTION authz_notify_row();
CREATE OR REPLACE TRIGGER group_capability_patterns_truncated
    AFTER TRUNCATE ON group_capability_patterns
    FOR EACH STATEMENT EXECUTE FUNCTION authz_notify_all();
