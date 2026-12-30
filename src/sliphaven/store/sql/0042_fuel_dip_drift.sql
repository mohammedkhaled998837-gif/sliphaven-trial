-- A dip is the only moment the yard learns what the tank really holds, and the difference it finds
-- is the whole point of doing it: a gauge that reads high all season is fuel the yard pays for and
-- never sells.
--
-- The movement records the size of the correction, but not its direction, and "40 litres" against a
-- tank means something different up than down. So a dip keeps the signed difference beside it, and
-- everything that is not a dip leaves it empty.

ALTER TABLE fuel_movements ADD COLUMN drift_milli INTEGER;

CREATE INDEX IF NOT EXISTS fuel_dips ON fuel_movements (kind, moved_on);
