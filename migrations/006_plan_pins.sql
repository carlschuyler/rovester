-- Pins the user adds to a plan's map themselves (kind "city" for now), kept apart from the
-- itinerary (plan_stops), which Claude Code rewrites whole.
CREATE TABLE plan_pins (
    id {id},
    conversation_id INTEGER NOT NULL REFERENCES conversations (id),
    name VARCHAR(200) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    created_at BIGINT NOT NULL
);

CREATE INDEX idx_plan_pins_conversation ON plan_pins (conversation_id);
