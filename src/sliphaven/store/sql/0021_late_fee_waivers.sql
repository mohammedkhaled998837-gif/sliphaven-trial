-- A late fee is charged by arithmetic and waived by judgement: the pump was down, the owner
-- was in hospital, the office was slow to send the bill. The waiver has to be visible on the
-- fee itself, because the next sweep would otherwise charge the same money again tomorrow and
-- the office would look like it never agreed to anything.
--
-- The waiver is recorded on the fee row and paid for with a credit note, so the invoice owes
-- less and the revenue reverses the way a credit note already does.

ALTER TABLE invoice_late_fees ADD COLUMN waived_cents INTEGER NOT NULL DEFAULT 0;
ALTER TABLE invoice_late_fees ADD COLUMN waived_on TEXT;
ALTER TABLE invoice_late_fees ADD COLUMN waive_reason TEXT;
