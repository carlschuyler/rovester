-- Links a place to a shape on the world map (map feature id, or its name when it has no id).
ALTER TABLE places ADD COLUMN map_key VARCHAR(100);
