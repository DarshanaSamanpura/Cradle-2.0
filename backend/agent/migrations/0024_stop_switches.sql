-- Stop switches: one agent seat, or every agent in a tenant (CRADLE-DECISIONS.md #92).
-- Two flags, never one written through the other: a seat works only while neither
-- is set. stopped_by is null when Cradle stopped the seat itself (the event limit, #93).
ALTER TABLE positions ADD COLUMN IF NOT EXISTS stopped_at TIMESTAMPTZ;
ALTER TABLE positions ADD COLUMN IF NOT EXISTS stopped_by UUID REFERENCES principals(id);
ALTER TABLE positions ADD COLUMN IF NOT EXISTS stop_reason TEXT;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS agents_stopped_at TIMESTAMPTZ;
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS agents_stopped_by UUID REFERENCES principals(id);
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS agents_stop_reason TEXT;
