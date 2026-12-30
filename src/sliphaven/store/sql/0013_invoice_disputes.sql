-- An owner who says a bill is wrong should not be chased for it while the office
-- checks. A dispute is two columns on the invoice rather than a new table: it is a
-- state of that invoice, it ends when the office says so, and the audit log already
-- records who set it and when.
--
-- The columns are nullable so every invoice written before this migration reads as
-- undisputed without a rewrite of the table.

ALTER TABLE invoices ADD COLUMN disputed_on TEXT;
ALTER TABLE invoices ADD COLUMN dispute_reason TEXT;
