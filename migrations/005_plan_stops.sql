-- A plan's itinerary, for its simple view: stops in order (kind "base", where you sleep, or
-- "stop", such as an airport), each base's day trips under it (parent_id). info says what the
-- place is. Written whole by an outside client (Claude Code) through the API.
CREATE TABLE plan_stops (
    id {id},
    conversation_id INTEGER NOT NULL REFERENCES conversations (id),
    parent_id INTEGER REFERENCES plan_stops (id),
    position INTEGER NOT NULL,
    name VARCHAR(200) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    arrive_on DATE,
    leave_on DATE,
    lat DOUBLE PRECISION,
    lon DOUBLE PRECISION,
    info TEXT
);

CREATE INDEX idx_plan_stops_conversation ON plan_stops (conversation_id);
