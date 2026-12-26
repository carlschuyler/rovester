-- Sign-in (password hashes in the same scrypt format as gnfj and pnis) and per-user places.
CREATE TABLE users (
    email VARCHAR(254) PRIMARY KEY,
    password_hash VARCHAR(200) NOT NULL,
    created_at BIGINT NOT NULL
);

CREATE TABLE sessions (
    digest CHAR(64) PRIMARY KEY,
    email VARCHAR(254) NOT NULL,
    expires_at BIGINT NOT NULL
);

ALTER TABLE places ADD COLUMN owner VARCHAR(254);
CREATE INDEX idx_places_owner ON places (owner);
