-- A marina has to know that a boat is insured and registered before it lets it
-- stay: the contract says so, the harbour master asks, and the dates lived on a
-- clipboard by the office door. One row per paper per vessel, replaced when the
-- certificate is renewed, so the report can say which boat has no cover before a
-- storm rather than after it.

CREATE TABLE vessel_documents (
    id TEXT PRIMARY KEY,
    vessel_id TEXT NOT NULL REFERENCES vessels(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('insurance', 'registration', 'survey', 'permit')),
    reference TEXT,
    expires_on TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (vessel_id, kind)
);

CREATE INDEX vessel_documents_expiry ON vessel_documents (expires_on);
