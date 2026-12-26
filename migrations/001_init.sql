-- {id} is the auto-numbered primary key, filled in per database by the database layer.
CREATE TABLE places (
    id {id},
    name VARCHAR(200) NOT NULL,
    kind VARCHAR(20) NOT NULL,
    parent_id INTEGER REFERENCES places (id),
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE visits (
    id {id},
    place_id INTEGER NOT NULL REFERENCES places (id),
    started_on DATE,
    ended_on DATE,
    notes TEXT
);

CREATE INDEX idx_places_parent ON places (parent_id);
CREATE INDEX idx_visits_place ON visits (place_id);
