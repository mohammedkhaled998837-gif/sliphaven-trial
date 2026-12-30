-- A finding that comes back is the yard's own record that the first fix did not hold: the cleat
-- tightened in June is loose again by August, and the fender board replaced in spring is worn
-- through again. Closing it a second time with no trace of the first is how a bad repair looks
-- like two unrelated pieces of bad luck.
--
-- So a finding remembers how many times it has come back, the day it came back last, and why.
-- The closure note is left as it was, because what the first fix claimed to do is the thing worth
-- reading beside the fact that it did not hold.

ALTER TABLE findings ADD COLUMN times_back INTEGER NOT NULL DEFAULT 0;
ALTER TABLE findings ADD COLUMN reopened_on TEXT;
ALTER TABLE findings ADD COLUMN reopen_note TEXT;

CREATE INDEX IF NOT EXISTS findings_reopened ON findings (times_back, berth_id);
