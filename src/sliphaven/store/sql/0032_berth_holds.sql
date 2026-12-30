-- A prospect who wants a berth and has not signed: the office agrees to keep the berth for them for
-- a week while the survey is booked, and then somebody takes it because nothing on the yard said it
-- was spoken for. A hold is that promise with an end date on it.
--
-- The hold is a claim on one berth until a day, so allocation has to see it the way it sees a
-- contract. It carries the name of whoever asked, because a berth held for nobody is a berth nobody
-- can be asked about when the week is up.

CREATE TABLE IF NOT EXISTS berth_holds (
    id TEXT PRIMARY KEY,
    berth_id TEXT NOT NULL REFERENCES berths (id) ON DELETE CASCADE,
    holder TEXT NOT NULL CHECK (length(trim(holder)) >= 2),
    contact TEXT,
    held_from TEXT NOT NULL,
    held_until TEXT NOT NULL,
    released_on TEXT,
    created_at TEXT NOT NULL,
    CHECK (held_until > held_from)
);

CREATE INDEX IF NOT EXISTS berth_holds_by_berth ON berth_holds (berth_id, held_until);
