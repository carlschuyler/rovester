-- The terminal chat: conversations and their messages, per user. A message's author is the
-- user ("you"), the app's own replies ("app") or an outside client such as Claude Code
-- ("claude"). view is a page the message offers to open. API tokens let those outside clients
-- write here (only their SHA-256 is stored, as for sessions).
CREATE TABLE conversations (
    id {id},
    owner VARCHAR(254) NOT NULL,
    title VARCHAR(200),
    created_at BIGINT NOT NULL
);

CREATE TABLE messages (
    id {id},
    conversation_id INTEGER NOT NULL REFERENCES conversations (id),
    author VARCHAR(20) NOT NULL,
    body TEXT NOT NULL,
    view VARCHAR(200),
    created_at BIGINT NOT NULL
);

CREATE TABLE api_tokens (
    digest CHAR(64) PRIMARY KEY,
    email VARCHAR(254) NOT NULL,
    name VARCHAR(100),
    created_at BIGINT NOT NULL
);

CREATE INDEX idx_conversations_owner ON conversations (owner);
CREATE INDEX idx_messages_conversation ON messages (conversation_id);
CREATE INDEX idx_api_tokens_email ON api_tokens (email);
