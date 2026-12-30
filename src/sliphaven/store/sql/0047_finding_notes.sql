-- A finding stands for weeks, and the office rings the contractor twice a week about it. What comes
-- back ("the cleat is ordered, Tuesday") is the answer the owner asks for at the gate, and it lives
-- in somebody's memory until it does not.
--
-- So a finding carries notes: what was said about it, when, and by whom. The note is not the closure:
-- a finding with six notes on it and no closure is a finding nobody has fixed, and the notes say why.

CREATE TABLE IF NOT EXISTS finding_notes (
    id TEXT PRIMARY KEY,
    finding_id TEXT NOT NULL REFERENCES findings (id) ON DELETE CASCADE,
    noted_on TEXT NOT NULL,
    author TEXT NOT NULL,
    body TEXT NOT NULL CHECK (length(trim(body)) >= 3),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS finding_notes_by_finding ON finding_notes (finding_id, noted_on);
