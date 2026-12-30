-- A meter fails, or the yard fits a smart one, and the berth gets a new meter with a new serial on a
-- day in the middle of a season. The reading on the old meter and the reading the new one starts at
-- are the only record that the month was split, and without them the next bill reads as a spike on
-- one side of the change and a refund on the other.
--
-- The serial is kept because the next person to stand at the pillar needs to know which meter the
-- figures on the bill came from, and the reason is kept because "failed" and "upgraded" are
-- different conversations with the owner.

CREATE TABLE IF NOT EXISTS meter_swaps (
    id TEXT PRIMARY KEY,
    berth_id TEXT NOT NULL REFERENCES berths (id) ON DELETE CASCADE,
    swapped_on TEXT NOT NULL,
    old_serial TEXT NOT NULL,
    new_serial TEXT NOT NULL,
    closing_kwh_milli INTEGER NOT NULL CHECK (closing_kwh_milli >= 0),
    opening_kwh_milli INTEGER NOT NULL CHECK (opening_kwh_milli >= 0),
    reason TEXT,
    created_at TEXT NOT NULL,
    CHECK (new_serial <> old_serial)
);

CREATE INDEX IF NOT EXISTS meter_swaps_by_berth ON meter_swaps (berth_id, swapped_on);
