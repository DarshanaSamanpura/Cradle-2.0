-- Tenants, and invitations into them. See agent/authz/tenancy.py and
-- AUTHORIZATION.md §3 ("Putting people in a tenant").

-- principals.tenant_id and the other tenant_id columns are not given a foreign
-- key to this table: existing deployments and tests carry tenant ids that were
-- never registered here, and a constraint would refuse to start them.
CREATE TABLE IF NOT EXISTS tenants (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (btrim(name) <> ''),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Only the token's hash is stored: whoever holds the token joins the tenant.
CREATE TABLE IF NOT EXISTS tenant_invitations (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    email TEXT NOT NULL CHECK (email = lower(btrim(email))),
    token_hash TEXT NOT NULL UNIQUE,
    invited_by UUID NOT NULL REFERENCES principals(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    accepted_at TIMESTAMPTZ,
    accepted_by UUID,
    revoked_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS tenant_invitations_tenant_idx ON tenant_invitations (tenant_id);
