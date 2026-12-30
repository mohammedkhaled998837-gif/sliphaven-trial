-- A reading corrected after its month was billed moves money, and the row has to say how much: a
-- bill questioned later is answered by the reading, the reason and the figure the invoice moved by,
-- in one place, rather than by three separate trails.

ALTER TABLE meter_readings ADD COLUMN rebill_cents INTEGER NOT NULL DEFAULT 0;
