-- A reading keyed wrong could only be deleted or lived with: the meter list showed a number nobody
-- believed and the next bill carried it. A correction keeps the reading in place, writes down what it
-- said before and why it changed, so the office can answer a bill that looks wrong months later.

ALTER TABLE meter_readings ADD COLUMN previous_kwh_milli INTEGER;

ALTER TABLE meter_readings ADD COLUMN corrected_on TEXT;

ALTER TABLE meter_readings ADD COLUMN correct_reason TEXT;
