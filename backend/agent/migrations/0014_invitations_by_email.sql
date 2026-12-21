-- Invitations are by email alone; the application verifies the email
-- (agent/authz/tenancy.py, DECISIONS.md #53). The token 0013 added is gone.
ALTER TABLE tenant_invitations DROP COLUMN IF EXISTS token_hash;

-- One open invitation per email and tenant: inviting again is a conflict, not a
-- second row nobody can tell apart.
CREATE UNIQUE INDEX IF NOT EXISTS tenant_invitations_open_idx
    ON tenant_invitations (tenant_id, email)
    WHERE accepted_at IS NULL AND revoked_at IS NULL;
