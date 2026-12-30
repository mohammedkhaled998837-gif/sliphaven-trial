-- Some notes are for the next person to open the account and some are for whoever answers the phone:
-- "do not take a cheque from this owner", "the berth is sublet to the yard next door". Burying those
-- in date order is how they get read after the mistake rather than before it.
--
-- A pin lifts a note to the top of the account without changing the day it was written, so the
-- history stays the history and the warning stays where somebody will see it.

ALTER TABLE owner_notes ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;
