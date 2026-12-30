-- What the office was told on the phone had nowhere to go: a promise to pay on Friday, a complaint
-- about the shower block, a change of address that has not reached the post yet. A note against the
-- owner keeps that where the next person to open the account will see it.

CREATE TABLE IF NOT EXISTS owner_notes (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES owners (id) ON DELETE CASCADE,
    noted_on TEXT NOT NULL,
    author TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS owner_notes_by_owner ON owner_notes (owner_id, noted_on);
