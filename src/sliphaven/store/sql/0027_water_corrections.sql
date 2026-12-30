-- Water readings had the same hole power did: a figure keyed wrong could only be lived with, and
-- the correction machinery now exists for both meters. A corrected water reading keeps what it said
-- before, why it changed and what the bill moved by, exactly as a power reading does.

ALTER TABLE water_readings ADD COLUMN previous_litres INTEGER;

ALTER TABLE water_readings ADD COLUMN corrected_on TEXT;

ALTER TABLE water_readings ADD COLUMN correct_reason TEXT;

ALTER TABLE water_readings ADD COLUMN rebill_cents INTEGER NOT NULL DEFAULT 0;
