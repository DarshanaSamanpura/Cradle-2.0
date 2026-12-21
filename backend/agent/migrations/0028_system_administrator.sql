-- Every organization has a System Administrator (CRADLE-DECISIONS.md #98): one
-- live human position per tenant is marked as the one who runs the system — a
-- position of its own, or one that also does other work (an owner who runs a
-- small garage's system too). Cradle's own system agent, the Screen Assistant,
-- sits beneath it.
ALTER TABLE positions ADD COLUMN IF NOT EXISTS system_administrator BOOLEAN NOT NULL
    DEFAULT false;
ALTER TABLE positions ADD CONSTRAINT position_system_administrator_human
    CHECK (NOT system_administrator OR (seat_type = 'human' AND implicit_for IS NULL));
CREATE UNIQUE INDEX IF NOT EXISTS positions_one_system_administrator
    ON positions ((COALESCE(tenant_id::text, ''))) WHERE system_administrator;
