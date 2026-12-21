-- Where an agent sits (CRADLE-DECISIONS.md #61, #62): a business agent, under the
-- business owner of its work, or a system agent, under whoever runs the system.
-- A label for people and screens, not a rule: nothing checks where a system
-- agent sits or what it holds. Human seats are always 'business'.
ALTER TABLE positions ADD COLUMN IF NOT EXISTS layer TEXT NOT NULL DEFAULT 'business'
    CHECK (layer IN ('business', 'system'));
ALTER TABLE positions ADD CONSTRAINT position_layer_agents_only
    CHECK (layer = 'business' OR seat_type = 'agent');
