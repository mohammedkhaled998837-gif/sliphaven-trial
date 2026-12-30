-- A seasonal holder goes away for a fortnight and lends the berth to a friend, and the yard finds out
-- when somebody else's boat is on it. The office usually allows it for a share of the nightly rate, so
-- the sublet is written down: who is on the berth, for which nights, what they paid a night, and what
-- the marina's share of it is.
--
-- The window has to sit inside the contract: a sublet that runs past the season is a boat on a berth
-- nobody has an agreement for. The guest's name and contact are kept because the yard has to be able
-- to reach whoever is actually on the mooring, not the holder who is away.

CREATE TABLE IF NOT EXISTS sublets (
    id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL REFERENCES contracts (id) ON DELETE CASCADE,
    guest TEXT NOT NULL CHECK (length(trim(guest)) >= 2),
    contact TEXT,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    nightly_cents INTEGER NOT NULL DEFAULT 0 CHECK (nightly_cents >= 0),
    share_bps INTEGER NOT NULL DEFAULT 0 CHECK (share_bps BETWEEN 0 AND 10000),
    cancelled_on TEXT,
    created_at TEXT NOT NULL,
    CHECK (end_date > start_date)
);

CREATE INDEX IF NOT EXISTS sublets_by_contract ON sublets (contract_id, start_date);
