-- A write-off is a decision that money will never arrive, and decisions get revisited: the
-- owner paid after all, the invoice was written off against the wrong berth, the office gave
-- up a week too early. Without a way back the only correction is a credit note, which says
-- the marina charged too much rather than that it stopped chasing and then started again.
--
-- A reversal marks the write-off row rather than deleting it: the decision was made and the
-- record has to keep saying so, with the day it was taken back and the reason beside it.

ALTER TABLE write_offs ADD COLUMN reversed_on TEXT;
ALTER TABLE write_offs ADD COLUMN reverse_reason TEXT;
