CREATE TABLE genie_chats (
    user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    state jsonb NOT NULL
);
