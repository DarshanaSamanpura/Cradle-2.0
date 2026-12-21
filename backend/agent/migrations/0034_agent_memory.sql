-- An agent seat's memory instructions (CRADLE-DECISIONS.md #106): four parts beside
-- its job — remember, never_remember, link_to, look_first. NULL means none agreed yet.
ALTER TABLE positions ADD COLUMN IF NOT EXISTS memory JSONB;
